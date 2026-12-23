"""End-to-end check: our app + the real Reacher binary + a pretend internet (world.py).

  sudo REACHER_BIN=/path/to/reacher_backend python -m tests.e2e.run [number of addresses]

Runs in its own mount namespace so /etc/resolv.conf can point at the pretend DNS server.
Real limits are lifted here and retry delays are shortened, because every server is on loopback.
"""
import asyncio
import csv
import io
import os
import subprocess
import sys
import tempfile
import time
from collections import Counter

if os.environ.get("E2E_INSIDE") != "1":
    f = tempfile.NamedTemporaryFile("w", delete=False)
    f.write("nameserver 127.0.0.1\n"); f.close()
    os.environ["E2E_INSIDE"] = "1"
    os.execvp("unshare", ["unshare", "-m", "sh", "-c", 'mount --bind "$0" /etc/resolv.conf && exec "$@"',
                          f.name, sys.executable, "-m", "tests.e2e.run", *sys.argv[1:]])

import dns.asyncresolver
import httpx

from app.config import Settings
from app.main import create_app
from .world import World

N = int(sys.argv[1]) if len(sys.argv) > 1 else 3000
KEY = "e2e-key-e2e-key-e2e-key"


async def wait_done(c, job, limit=900):
    t = time.time()
    while time.time() - t < limit:
        j = (await c.get(f"/v1/jobs/{job}")).json()
        if j["state"] == "done":
            return j
        await asyncio.sleep(0.5)
    raise SystemExit(f"job didn't finish: {j} {(await c.get('/v1/status')).json()}")


async def rows(c, job):
    r = await c.get(f"/v1/jobs/{job}/download")
    return list(csv.DictReader(io.StringIO(r.text.lstrip("\ufeff"))))


def as_csv(emails):
    return "Name,Email\n" + "".join(f"Person {i},{e}\n" for i, e in enumerate(emails))


async def main():
    world = World()
    await world.start()
    env = {**os.environ, "RCH__HTTP_PORT": "18080", "RCH__HEADER_SECRET": "s3cret", "RCH__SMTP_TIMEOUT": "10",
           "RCH__HELLO_NAME": "verify.example.com", "RCH__FROM_EMAIL": "check@verify.example.com", "RUST_LOG": "error"}
    reacher = subprocess.Popen([os.environ["REACHER_BIN"]], env=env, cwd=os.environ.get("REACHER_CWD", "."),
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    tmp = tempfile.mkdtemp()
    s = Settings(api_key=KEY, db_path=f"{tmp}/e2e.db", reacher_url="http://127.0.0.1:18080", reacher_secret="s3cret",
                 max_per_minute=10**6, max_per_day=10**6, concurrency=40, small_host_gap=0, big_host_gap=0,
                 big_host_concurrency=20, retry_delays=(2, 2, 2), canaries=["founder@ourteam.com"], canary_every=2000)
    app = create_app(s, resolver=dns.asyncresolver.Resolver("/etc/resolv.conf"))
    engine = app.state.engine
    # Everything in this world shares three "mail hosts"; let them run in parallel.
    engine.host_ready = lambda key: engine.busy[key] < 20
    failures = []

    def check(name, ok, info=""):
        print(("PASS " if ok else "FAIL ") + name, info)
        ok or failures.append(name)

    try:
        async with app.router.lifespan_context(app), httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://t", headers={"X-API-Key": KEY}, timeout=60) as c:
            for _ in range(50):
                if v := await engine.reacher.version():
                    break
                await asyncio.sleep(0.2)
            print("Reacher", v)

            # 1. A big list, every answer compared with the truth.
            emails = world.make_emails(N)
            t = time.time()
            job = (await c.post("/v1/jobs", files={"file": ("list.csv", as_csv(emails))})).json()["id"]
            j = await wait_done(c, job)
            took = time.time() - t
            got = {r["Email"]: r for r in await rows(c, job)}
            wrong = Counter()
            for e in emails:
                status, reasons = world.expected(e)
                r = got[e]
                if r["ev_status"] != status or r["ev_reason"] not in reasons:
                    wrong[(world.kind[e.split("@")[1]], status, r["ev_status"], r["ev_reason"])] += 1
            check(f"{N} addresses match the truth", not wrong and len(got) == N, dict(wrong))
            probes = app.state.db.val("SELECT count(*) FROM probes")
            print(f"     {took:.0f}s, {probes} mailbox checks for {N} addresses, {world.connections} connections")
            print("    ", j["by_action"], j["by_reason"])

            # 2. The same list again costs nothing, except for addresses with no fresh answer.
            before = app.state.db.val("SELECT count(*) FROM probes")
            again = (await c.post("/v1/jobs", files={"file": ("again.csv", as_csv(emails))})).json()
            await wait_done(c, again["id"])
            extra = app.state.db.val("SELECT count(*) FROM probes") - before
            check("second upload uses saved results", extra == 0, f"{extra} new checks")

            # 3. Large providers block our IP half way. Good addresses must not end up "invalid".
            fresh = World(seed=99)
            world.kind.update({k.replace("company", "firm"): v for k, v in fresh.kind.items() if v in ("google", "microsoft")})
            firms = [d for d in world.kind if d.startswith("firm")]
            good = [f"ok.{i}@{d}" for i, d in enumerate(firms * 2)][:600]
            raw = await engine.reacher.check(good[0])
            world.blocked = True
            raw = await engine.reacher.check(good[0])
            print("     what Reacher alone says about a good address while blocked:", raw["is_reachable"])
            job = (await c.post("/v1/jobs", files={"file": ("blocked.csv", as_csv(good))})).json()["id"]
            for _ in range(240):
                if engine.paused():
                    break
                await asyncio.sleep(0.25)
            await asyncio.sleep(1)
            st = (await c.get("/v1/status")).json()
            j = (await c.get(f"/v1/jobs/{job}")).json()
            check("the block is noticed and checks pause", bool(st["paused"]), st["paused"])
            check("no good address is left marked invalid", j["by_status"].get("invalid", 0) == 0, j["by_status"])
            world.blocked = False
            await c.post("/v1/resume")
            j = await wait_done(c, job)
            check("after resuming, all are found safe", j["by_status"] == {"safe": len(good)}, j["by_status"])
    finally:
        reacher.terminate()
    raise SystemExit(f"{len(failures)} failed" if failures else 0)


asyncio.run(main())
