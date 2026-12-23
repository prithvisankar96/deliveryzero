"""HTTP API and web page."""
import csv
import io
import json
import logging
import re
import secrets
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path

import asyncio
from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import address, csvio
from .config import Settings
from .db import DB
from .engine import Engine
from .reacher import Reacher

STATIC = Path(__file__).parent / "static"

EVENT_TYPES = {
    "delivered": "delivered", "opened": "delivered", "open": "delivered", "clicked": "delivered",
    "click": "delivered", "replied": "delivered", "reply": "delivered",
    "bounced": "hard_bounce", "bounce": "hard_bounce", "hard bounce": "hard_bounce", "hardbounce": "hard_bounce",
    "unsubscribed": "unsubscribed", "unsubscribe": "unsubscribed", "opted out": "unsubscribed",
    "complaint": "complaint", "complained": "complaint", "spam": "complaint", "spam complaint": "complaint",
}


def iso(t):
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if t else None


class VerifyIn(BaseModel):
    email: str = Field(max_length=1000)
    force: bool = False                      # ignore a saved result
    wait: int = Field(default=60, ge=0, le=120)


class SuppressIn(BaseModel):
    entries: list[str] = Field(max_length=50_000)   # addresses, or @domain.com


def create_app(s: Settings | None = None, *, reacher: Reacher | None = None, resolver=None, background=True) -> FastAPI:
    s = s or Settings()
    if len(s.api_key) < 20:
        raise SystemExit("API_KEY must be set to at least 20 characters. Run ./setup.sh to generate one.")
    db = DB(s)
    engine = Engine(s, db, reacher or Reacher(s), resolver)

    @asynccontextmanager
    async def lifespan(_):
        if background:
            engine.start()
        yield
        await engine.stop()
        await engine.reacher.close()
        db.c.close()

    app = FastAPI(title="Email verifier", version="1.0", lifespan=lifespan, docs_url="/docs", redoc_url=None)
    app.state.engine, app.state.db = engine, db

    def auth(x_api_key: str = Header(default="")):
        if not secrets.compare_digest(x_api_key.encode(), s.api_key.encode()):
            raise HTTPException(401, "Missing or wrong X-API-Key header")

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        r = await call_next(request)
        r.headers["X-Content-Type-Options"] = "nosniff"
        r.headers["X-Frame-Options"] = "DENY"
        r.headers["Referrer-Policy"] = "no-referrer"
        if not request.url.path.startswith(("/docs", "/openapi")):
            r.headers["Content-Security-Policy"] = "default-src 'self'; frame-ancestors 'none'"
        return r

    @app.exception_handler(csvio.BadCSV)
    async def bad_csv(_, e):
        return JSONResponse({"detail": str(e)}, 400)

    async def read_upload(file: UploadFile) -> bytes:
        data = await file.read(s.max_upload_mb * 1024 * 1024 + 1)
        if len(data) > s.max_upload_mb * 1024 * 1024:
            raise HTTPException(413, f"The file is larger than {s.max_upload_mb} MB")
        return data

    # ------------------------------------------------------------------ single

    def result(email: str) -> dict | None:
        r = db.one("SELECT * FROM email_results WHERE email=?", email)
        return r and {"email": email, "action": r["action"], "status": r["status"], "reason": r["reason"],
                      "suggestion": r["suggestion"], "provider": r["provider"], "detail": r["detail"],
                      "checked_at": iso(r["checked_at"]),
                      "domain_history": {"delivered": r["delivered"], "bounced": r["bounced"]}}

    @app.post("/v1/verify", dependencies=[Depends(auth)])
    async def verify(body: VerifyIn):
        """Check one address. Answers 202 with status "pending" if it isn't settled within `wait` seconds."""
        email, problem = address.parse(body.email)
        if problem == "blank":
            raise HTTPException(400, "email is blank")
        engine.enqueue([email], priority=0, force=body.force)
        deadline = time.monotonic() + body.wait
        while True:
            r = result(email)
            if r and r["status"] != "pending":
                return r
            if time.monotonic() >= deadline:
                return JSONResponse(r, 202)
            await asyncio.sleep(0.2)

    @app.get("/v1/results/{email}", dependencies=[Depends(auth)])
    async def get_result(email: str):
        r = result(address.parse(email)[0])
        if not r:
            raise HTTPException(404, "Never checked")
        return r

    # -------------------------------------------------------------------- jobs

    def job_info(j) -> dict:
        counts = {"status": {}, "action": {}, "reason": {}}
        why = {}
        for r in db.all("SELECT status, action, reason, count(*) n FROM row_results WHERE job_id=? GROUP BY 1,2,3", j["id"]):
            for k in counts:
                if r[k]:
                    counts[k][r[k]] = counts[k].get(r[k], 0) + r["n"]
            if r["reason"]:
                by = why.setdefault(r["action"], {})
                by[r["reason"]] = by.get(r["reason"], 0) + r["n"]
        pending = counts["status"].get("pending", 0)
        return {"id": j["id"], "filename": j["filename"], "email_column": j["email_column"],
                "state": "cancelled" if j["cancelled"] else "done" if j["finished_at"] or not pending else "running",
                "total": j["total"], "pending": pending,
                "retrying": db.val("""SELECT count(*) FROM job_rows r JOIN emails e ON e.email=r.email WHERE r.job_id=?
                                      AND r.status IS NULL AND e.stage!='done' AND e.attempts>0""", j["id"]),
                "by_action": counts["action"], "by_status": counts["status"], "by_reason": counts["reason"],
                "reasons_by_action": why,
                "created_at": iso(j["created_at"]), "finished_at": iso(j["finished_at"])}

    def get_job(job_id):
        j = db.one("SELECT * FROM jobs WHERE id=?", job_id)
        if not j:
            raise HTTPException(404, "No such job")
        return j

    @app.post("/v1/jobs", status_code=201, dependencies=[Depends(auth)])
    async def create_job(file: UploadFile = File(), email_column: str | None = Form(default=None)):
        """Upload a CSV. Finds the email column by itself unless `email_column` names one."""
        data = await read_upload(file)

        def prepare():
            header, rows = csvio.read(data, s.max_rows)
            col = csvio.find_email_column(header, rows, email_column)
            seen, out = {}, []          # a dict, so addresses are checked in file order
            for i, r in enumerate(rows):
                email = address.parse(r[col])[0] or None
                out.append((i, json.dumps(r, ensure_ascii=False), email, int(email in seen)))
                if email:
                    seen[email] = True
            return header, col, list(seen), out

        header, col, emails, rows = await asyncio.to_thread(prepare)
        job_id = secrets.token_hex(6)
        with db.tx():
            db.run("INSERT INTO jobs(id, filename, email_column, columns, total, created_at) VALUES(?,?,?,?,?,?)",
                   job_id, (file.filename or "upload.csv")[:200], header[col], json.dumps(header), len(rows), time.time())
            db.c.executemany("INSERT INTO job_rows(job_id, row_no, raw, email, duplicate) VALUES(?,?,?,?,?)",
                             [(job_id, *r) for r in rows])
            engine.enqueue(emails)
        return job_info(get_job(job_id))

    @app.get("/v1/jobs", dependencies=[Depends(auth)])
    async def list_jobs(limit: int = Query(default=20, ge=1, le=100)):
        return [job_info(j) for j in db.all("SELECT * FROM jobs ORDER BY created_at DESC LIMIT ?", limit)]

    @app.get("/v1/jobs/{job_id}", dependencies=[Depends(auth)])
    async def read_job(job_id: str):
        return job_info(get_job(job_id))

    @app.get("/v1/jobs/{job_id}/download", dependencies=[Depends(auth)])
    async def download(job_id: str, action: str | None = Query(default=None, pattern="^(send|review|skip|wait)$"),
                       keep_duplicates: bool = True):
        """Your original file plus the ev_ columns. Works while a job is still running."""
        j = get_job(job_id)
        out = io.StringIO()
        w = csv.writer(out)
        w.writerow(json.loads(j["columns"]) + csvio.OUR_COLUMNS)
        for r in db.all("""SELECT * FROM row_results WHERE job_id=? AND (? IS NULL OR action=?)
                           AND (? OR duplicate=0) ORDER BY row_no""", job_id, action, action, keep_duplicates):
            w.writerow(json.loads(r["raw"]) + [r["action"], r["status"], r["reason"], r["suggestion"] or "",
                                               r["provider"] or "", "yes" if r["duplicate"] else "",
                                               iso(r["checked_at"]) or ""])
        name = re.sub(r"[^\w.-]+", "_", re.sub(r"\.\w+$", "", j["filename"]), flags=re.ASCII) or "list"
        return Response("\ufeff" + out.getvalue(), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{name}_{action or "verified"}.csv"'})

    def drop_orphans(job_id):
        """Stop checking addresses that only this job was waiting for."""
        db.run("""DELETE FROM emails WHERE stage!='done' AND email IN (SELECT email FROM job_rows WHERE job_id=?)
                  AND NOT EXISTS (SELECT 1 FROM job_rows r JOIN jobs j ON j.id=r.job_id
                                  WHERE r.email=emails.email AND j.id!=? AND j.cancelled=0 AND j.finished_at IS NULL)""",
               job_id, job_id)

    @app.post("/v1/jobs/{job_id}/cancel", dependencies=[Depends(auth)])
    async def cancel(job_id: str):
        if get_job(job_id)["finished_at"]:
            raise HTTPException(409, "This job has already finished")
        with db.tx():
            db.run("UPDATE jobs SET cancelled=1 WHERE id=?", job_id)
            drop_orphans(job_id)
        return job_info(get_job(job_id))

    @app.delete("/v1/jobs/{job_id}", status_code=204, dependencies=[Depends(auth)])
    async def delete_job(job_id: str):
        """Delete an uploaded list. Saved results for its addresses expire on their own."""
        get_job(job_id)
        with db.tx():
            drop_orphans(job_id)
            db.run("DELETE FROM jobs WHERE id=?", job_id)

    # ----------------------------------------------------------------- history

    def suppress(items):
        """items: (address or @domain, reason)"""
        db.c.executemany("""INSERT INTO suppressions VALUES(?,?,?) ON CONFLICT(entry) DO UPDATE SET reason=excluded.reason
                            WHERE suppressions.reason='hard_bounce'""", [(e, why, time.time()) for e, why in items])

    @app.post("/v1/history", dependencies=[Depends(auth)])
    async def import_history(file: UploadFile = File(), type: str | None = Form(default=None)):
        """Import what happened after you sent: a CSV with an email column and either an event column
        (event / type / status) or one `type` for the whole file. An optional date column is used if present."""
        data = await read_upload(file)
        header, rows = csvio.read(data, 500_000)
        col = csvio.find_email_column(header, rows)
        low = [h.lower().strip() for h in header]
        kind_col = next((low.index(n) for n in ("event", "type", "status", "event type") if n in low), None)
        date_col = next((low.index(n) for n in ("date", "timestamp", "time", "sent at", "event date") if n in low), None)
        norm = lambda x: x.lower().strip().replace("_", " ").replace("-", " ")
        fixed = None
        if type:
            fixed = EVENT_TYPES.get(norm(type))
            if not fixed:
                raise HTTPException(400, "type must be delivered, bounced, unsubscribed or complaint")
        elif kind_col is None:
            raise HTTPException(400, "Add an 'event' column (delivered, bounced, unsubscribed, complaint) or choose one type for the file")
        today = time.strftime("%Y-%m-%d", time.gmtime())
        events, ignored = [], {}
        for r in rows:
            email, problem = address.parse(r[col])
            kind = fixed or EVENT_TYPES.get(norm(r[kind_col]))
            if problem or not kind:
                why = problem or r[kind_col].strip()[:40] or "no event"
                ignored[why] = ignored.get(why, 0) + 1
                continue
            m = re.match(r"\d{4}-\d\d-\d\d", r[date_col].strip()) if date_col is not None else None
            events.append((email, address.split(email)[1], kind, m.group() if m else today))
        with db.tx():
            db.c.executemany("INSERT OR IGNORE INTO events VALUES(?,?,?,?)", events)
            suppress([(e, k) for e, _, k, _ in events if k != "delivered"])
            db.c.executemany("UPDATE emails SET expires_at=0 WHERE email=?", [(e[0],) for e in events])
            for d in {e[1] for e in events}:
                db.run("""INSERT INTO domains(domain, delivered, bounced) VALUES(?1,
                            (SELECT count(DISTINCT email) FROM events WHERE domain=?1 AND type='delivered'
                              AND email NOT IN (SELECT email FROM events WHERE domain=?1 AND type='hard_bounce')),
                            (SELECT count(DISTINCT email) FROM events WHERE domain=?1 AND type='hard_bounce'))
                          ON CONFLICT(domain) DO UPDATE SET delivered=excluded.delivered, bounced=excluded.bounced""", d)
        got = {}
        for e in events:
            got[e[2]] = got.get(e[2], 0) + 1
        return {"imported": got, "ignored": ignored}

    @app.post("/v1/suppressions", dependencies=[Depends(auth)])
    async def add_suppressions(body: SuppressIn):
        good, bad = [], []
        for x in body.entries:
            c = address.clean(x)
            whole_domain = c.startswith("@")
            e, problem = address.parse("x" + c if whole_domain else c)
            (bad if problem else good).append(x if problem else e[1:] if whole_domain else e)
        with db.tx():
            suppress([(e, "manual") for e in good])
        return {"added": len(good), "rejected": bad}

    @app.delete("/v1/suppressions/{entry}", status_code=204, dependencies=[Depends(auth)])
    async def remove_suppression(entry: str):
        if not db.run("DELETE FROM suppressions WHERE entry=?", address.clean(entry)):
            raise HTTPException(404, "Not on the list")
        db.run("UPDATE emails SET expires_at=0 WHERE email=? OR '@'||domain=?", address.clean(entry), address.clean(entry))

    # ------------------------------------------------------------------ system

    @app.get("/v1/status", dependencies=[Depends(auth)])
    async def status():
        st = engine.status()
        st["daily_limit_until"] = iso(st["daily_limit_until"])
        return st

    @app.post("/v1/resume", dependencies=[Depends(auth)])
    async def resume():
        """Carry on after an automatic pause."""
        engine.resume()
        return await status()

    @app.get("/health")
    async def health():
        alive = not background or all(not t.done() for t in engine.tasks)
        return JSONResponse({"ok": alive}, 200 if alive else 503)

    @app.get("/", include_in_schema=False)
    async def index():
        return FileResponse(STATIC / "index.html")

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app


def main():
    import uvicorn
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    # One process on purpose: the worker runs inside it and SQLite has a single writer.
    uvicorn.run(create_app(), host="0.0.0.0", port=8000, access_log=False)


if __name__ == "__main__":
    main()
