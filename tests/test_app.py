import csv
import io
import json
import time

import httpx
import pytest

from app import address, csvio, mx
from app.config import Settings
from app.main import create_app
from app.reacher import Reacher, interpret
from tests.fake_reacher import answer

KEY = "test-key-test-key-test-key"


class Clock:
    def __init__(self): self.t = time.time()
    def __call__(self): return self.t


class Env:
    """The app with a fake Reacher, fake DNS and a clock we can move."""

    def __init__(self, tmp_path, monkeypatch, **settings):
        self.calls, self.reply, self.down = [], answer, False
        self.mx = {}

        def handler(req):
            if self.down:
                raise httpx.ConnectError("refused")
            email = json.loads(req.content)["to_email"]
            self.calls.append(email)
            return httpx.Response(200, json=self.reply(email))

        async def lookup(domain, resolver=None):
            if domain in self.mx:
                return self.mx[domain]
            return mx.MX("ok", f"mx.{domain}", "other")

        monkeypatch.setattr(mx, "lookup", lookup)
        s = Settings(api_key=KEY, db_path=str(tmp_path / "t.db"), **settings)
        self.app = create_app(s, reacher=Reacher(s, httpx.MockTransport(handler)), background=False)
        self.engine, self.db = self.app.state.engine, self.app.state.db
        self.clock = self.engine.clock = Clock()
        self.http = httpx.AsyncClient(transport=httpx.ASGITransport(app=self.app), base_url="http://t", headers={"X-API-Key": KEY})

    async def drain(self, seconds=0):
        """Do everything that's due, `seconds` from now."""
        self.clock.t += seconds
        while rows := self.db.all("SELECT email FROM emails WHERE stage='new' AND next_at<=?", self.clock()):
            for r in rows:
                await self.engine.triage(r["email"])
        while not self.engine.paused():
            if self.engine.canary_due():
                await self.engine.run_canaries()
                continue
            self.clock.t += 10
            if self.engine.budget()[0] <= 0 or not (r := self.engine.pick()):
                break
            await self.engine.check_mailbox(r["email"], r["domain"], r["host_key"])
        self.engine.close_finished_jobs()

    async def upload(self, text, **form):
        r = await self.http.post("/v1/jobs", files={"file": ("list.csv", text)}, data=form)
        assert r.status_code == 201, r.text
        return r.json()["id"]

    async def rows(self, job, **params):
        r = await self.http.get(f"/v1/jobs/{job}/download", params=params)
        return list(csv.DictReader(io.StringIO(r.text.lstrip("\ufeff"))))

    async def one(self, email):
        return (await self.http.get(f"/v1/results/{email}")).json()

    async def check(self, *emails):
        job = await self.upload("email\n" + "\n".join(emails) + "\n")
        await self.drain()
        return job


@pytest.fixture
def env(tmp_path, monkeypatch):
    return lambda **kw: Env(tmp_path, monkeypatch, **kw)


# ------------------------------------------------------------------- addresses

@pytest.mark.parametrize("raw,email,problem", [
    ("  Asha.Rao@Acme.COM ", "asha.rao@acme.com", None),
    ("Asha Rao <asha@acme.com>", "asha@acme.com", None),
    ("mailto:asha@acme.com?subject=x", "asha@acme.com", None),
    ("asha@acme.com;", "asha@acme.com", None),
    ("\u200basha@acme.com", "asha@acme.com", None),
    ("asha@bücher.de", "asha@xn--bcher-kva.de", None),
    ("asha@@acme.com", "asha@@acme.com", "bad_syntax"),
    ("asha at acme.com", "asha at acme.com", "bad_syntax"),
    ("", "", "blank"),
])
def test_parse(raw, email, problem):
    assert address.parse(raw) == (email, problem)


def test_disposable_includes_subdomains():
    assert address.is_disposable("mailinator.com") and address.is_disposable("x.mailinator.com")
    assert not address.is_disposable("gmail.com")


def test_mx_providers():
    assert mx.provider_of("acme-com.mail.protection.outlook.com") == "microsoft"
    assert mx.provider_of("outlook-com.olc.protection.outlook.com") == "microsoft_consumer"
    assert mx.provider_of("aspmx.l.google.com") == "google"
    assert mx.provider_of("mail.acme.com") == "other"


# ------------------------------------------------------------------------- csv

def test_csv_shapes():
    h, r = csvio.read("Name;E-Mail\nA;a@x.com\n".encode("utf-8-sig"), 10)
    assert h == ["Name", "E-Mail"] and csvio.find_email_column(h, r) == 1
    h, r = csvio.read(b"a@x.com\nb@x.com\n", 10)          # no header
    assert h == ["column_1"] and len(r) == 2
    h, r = csvio.read("Name,Email\nJosé,j@x.com\n".encode("cp1252"), 10)
    assert r[0][0] == "José"
    h, r = csvio.read(b'Company,Email\n"Acme, Inc",a@x.com,extra\n', 10)
    assert r[0] == ["Acme, Inc", "a@x.com", "extra"] and len(h) == 3
    for bad in (b"", b"PK\x03\x04zip", b"Email\n"):
        with pytest.raises(csvio.BadCSV):
            csvio.read(bad, 10)
    with pytest.raises(csvio.BadCSV):
        csvio.read(b"e\na@x.com\nb@x.com\n", 1)


# --------------------------------------------------------------------- verdicts

def smtp(**kw):
    return {"smtp": {"can_connect_smtp": True, "has_full_inbox": False, "is_catch_all": False,
                     "is_deliverable": True, "is_disabled": False, **kw}, "mx": {"accepts_mail": True}}


@pytest.mark.parametrize("data,kw,expected", [
    (smtp(), {}, ("safe", "mailbox_exists")),
    (smtp(), {"role": True}, ("risky", "role_account")),
    (smtp(), {"provider": "yahoo"}, ("risky", "provider_accepts_all")),
    (smtp(is_catch_all=True), {}, ("risky", "catch_all")),
    (smtp(is_deliverable=False), {}, ("invalid", "mailbox_not_found")),
    (smtp(is_deliverable=False, is_disabled=True), {}, ("invalid", "mailbox_disabled")),
    (smtp(is_deliverable=False, has_full_inbox=True), {}, ("risky", "full_inbox")),
    ({"smtp": {"error": {"type": "AsyncSmtpError", "message": "transient: 4.7.1 Greylisted"}}}, {}, ("unknown", "greylisted")),
    ({"smtp": {"error": {"type": "AsyncSmtpError", "message": "x"}, "description": "IpBlacklisted"}}, {}, ("unknown", "ip_blocked")),
    ({"smtp": {"error": {"type": "Timeout", "message": {"secs": 45}}}}, {}, ("unknown", "timeout")),
    ({"mx": {"error": "boom"}}, {}, ("unknown", "dns_error")),
])
def test_interpret(data, kw, expected):
    v = interpret(data, **{"role": False, "provider": None, **kw})
    assert (v.status, v.reason) == expected


# --------------------------------------------------------------------- pipeline

async def test_a_mixed_list(env):
    e = env()
    e.mx = {"nowhere.com": mx.MX("no_domain"), "nullmx.com": mx.MX("refuses_mail")}
    job = await e.upload(
        "Name,Email\nA,Ok@acme.com\nB,gone@acme.com\nC,info@acme.com\nD,x@nowhere.com\nE,x@nullmx.com\n"
        "F,x@mailinator.com\nG,asha@gmial.com\nH,not an email\nI,\nJ,ok@acme.com\n")
    await e.drain()
    got = {r["Name"]: (r["ev_action"], r["ev_reason"]) for r in await e.rows(job)}
    assert got == {
        "A": ("send", "mailbox_exists"), "B": ("skip", "mailbox_not_found"), "C": ("review", "role_account"),
        "D": ("skip", "no_domain"), "E": ("skip", "refuses_mail"), "F": ("skip", "disposable"),
        "G": ("review", "likely_typo"), "H": ("skip", "bad_syntax"), "I": ("skip", "blank"),
        "J": ("send", "mailbox_exists")}
    assert sorted(e.calls) == ["gone@acme.com", "info@acme.com", "ok@acme.com"]   # cheap checks settled the rest
    assert [r["Name"] for r in await e.rows(job, action="send", keep_duplicates=False)] == ["A"]
    assert (await e.rows(job))[6]["ev_suggestion"] == "asha@gmail.com"
    assert (await e.http.get(f"/v1/jobs/{job}")).json()["state"] == "done"


async def test_catch_all_is_asked_once_and_history_settles_it(env):
    e = env()
    job = await e.check(*[f"p{i}@catchall.com" for i in range(20)])
    assert len(e.calls) == 1
    assert {r["ev_action"] for r in await e.rows(job)} == {"review"}
    good = "email,event\n" + "".join(f"q{i}@catchall.com,delivered\n" for i in range(60))
    await e.http.post("/v1/history", files={"file": ("h.csv", good)})
    assert {r["ev_action"] for r in await e.rows(job)} == {"send"}
    bad = "email,event\n" + "".join(f"b{i}@catchall.com,bounced\n" for i in range(10))
    await e.http.post("/v1/history", files={"file": ("h.csv", bad)})
    assert {r["ev_action"] for r in await e.rows(job)} == {"skip"}


async def test_unsubscribe_reaches_old_results_and_new_uploads(env):
    e = env()
    job = await e.check("ok@acme.com")
    assert (await e.rows(job))[0]["ev_action"] == "send"
    r = await e.http.post("/v1/history", files={"file": ("h.csv", "email\nok@acme.com\n")}, data={"type": "unsubscribed"})
    assert r.json()["imported"] == {"unsubscribed": 1}
    assert (await e.rows(job))[0]["ev_action"] == "skip"
    again = await e.check("ok@acme.com")
    assert (await e.rows(again))[0]["ev_reason"] == "unsubscribed"


async def test_whole_domain_suppression(env):
    e = env()
    r = await e.http.post("/v1/suppressions", json={"entries": ["@Acme.com", "junk"]})
    assert r.json() == {"added": 1, "rejected": ["junk"]}
    job = await e.check("ok@acme.com")
    assert (await e.rows(job))[0]["ev_status"] == "suppressed" and not e.calls
    await e.http.delete("/v1/suppressions/@acme.com")
    assert (await e.rows(await e.check("ok@acme.com")))[0]["ev_action"] == "send"


async def test_results_are_reused_until_they_expire(env):
    e = env()
    await e.check("ok@acme.com")
    await e.check("ok@acme.com")
    assert len(e.calls) == 1
    e.clock.t += 31 * 86400
    await e.check("ok@acme.com")
    assert len(e.calls) == 2


async def test_unknown_is_retried_then_reported(env):
    e = env()
    job = await e.check("slow@acme.com", "ok@acme.com")
    assert e.calls == ["slow@acme.com"]           # the server is silent, so nobody else there is tried yet
    for wait in (900, 3600, 4 * 3600):
        await e.drain(wait)
    r = {x["email"]: x for x in await e.rows(job)}
    assert r["slow@acme.com"]["ev_reason"] == "timeout" and r["slow@acme.com"]["ev_action"] == "review"


async def test_reacher_down_costs_the_address_nothing(env, monkeypatch):
    e = env()
    async def no_sleep(_): pass
    monkeypatch.setattr("app.engine.asyncio.sleep", no_sleep)
    e.down = True
    e.engine.enqueue(["ok@acme.com"])
    await e.engine.triage("ok@acme.com")
    r = e.engine.pick()
    await e.engine.check_mailbox(r["email"], r["domain"], r["host_key"])
    assert e.engine.reacher_error and e.db.val("SELECT attempts FROM emails") == 0
    e.down = False
    await e.drain(120)
    assert (await e.one("ok@acme.com"))["action"] == "send" and not e.engine.reacher_error


async def test_daily_limit(env):
    e = env(max_per_day=5)
    job = await e.check(*[f"ok@a{i}.com" for i in range(12)])
    assert len(e.calls) == 5
    assert (await e.http.get("/v1/status")).json()["daily_limit_until"]
    await e.drain(86400)
    await e.drain(86400)
    assert (await e.http.get(f"/v1/jobs/{job}")).json()["by_action"] == {"send": 12}


async def test_same_small_host_is_not_hammered(env):
    e = env()
    e.engine.enqueue(["a@acme.com", "b@acme.com"])
    for x in ("a@acme.com", "b@acme.com"):
        await e.engine.triage(x)
    first = e.engine.pick()
    e.engine.last_start[first["host_key"]] = e.clock()
    assert e.engine.pick() is None
    e.clock.t += 6
    assert e.engine.pick()


# ------------------------------------------------------------------ self-defence

def nobody_exists(email):
    return {**answer(email), "smtp": {**answer("ok@acme.com")["smtp"], "is_deliverable": False}}


async def test_canary_catches_a_silent_block(env):
    e = env(canaries=["me@ourteam.com"])
    await e.check("ok@first.com")
    e.reply = nobody_exists                          # blocked: everything now looks invalid
    job = await e.check(*[f"ok@b{i}.com" for i in range(60)])
    assert "probably blocked" in e.engine.paused()
    info = (await e.http.get(f"/v1/jobs/{job}")).json()
    assert info["by_status"] == {"pending": 60}      # nothing false was kept
    e.reply = answer
    await e.http.post("/v1/resume")
    await e.drain(60)
    assert (await e.http.get(f"/v1/jobs/{job}")).json()["by_action"] == {"send": 60}


async def test_without_canaries_an_invalid_spike_pauses_once(env):
    e = env()
    e.reply = nobody_exists
    await e.check(*[f"ok@b{i}.com" for i in range(60)])
    assert e.engine.paused()
    await e.http.post("/v1/resume")
    await e.drain(60)
    assert not e.engine.paused()                     # the operator looked and said go on


async def test_open_blocklisting_pauses(env):
    e = env()
    await e.check(*[f"blocked@b{i}.com" for i in range(30)])
    assert "refused our IP" in e.engine.paused() and len(e.calls) == 5


async def test_dead_servers_at_the_end_of_a_list_do_not_pause(env):
    e = env()
    await e.check(*[f"ok@a{i}.com" for i in range(60)], *[f"slow@d{i}.com" for i in range(15)])
    for wait in (900, 3600, 4 * 3600):
        await e.drain(wait)
    assert not e.engine.paused()


# --------------------------------------------------------------------------- api

async def test_auth_and_bad_input(env):
    e = env()
    assert (await e.http.get("/v1/jobs", headers={"X-API-Key": "nope"})).status_code == 401
    assert (await e.http.get("/v1/jobs", headers={"X-API-Key": ""})).status_code == 401
    assert (await e.http.get("/")).status_code == 200
    r = await e.http.post("/v1/jobs", files={"file": ("x.csv", "a,b\n1,2\n")})
    assert r.status_code == 400 and "email" in r.json()["detail"]
    assert (await e.http.get("/v1/jobs/nope")).status_code == 404
    with pytest.raises(SystemExit):
        create_app(Settings(api_key="short", db_path=":memory:"))


async def test_cancel_keeps_addresses_other_jobs_need(env):
    e = env()
    a = await e.upload("email\nok@one.com\nok@two.com\n")
    b = await e.upload("email\nok@two.com\n")
    await e.http.post(f"/v1/jobs/{a}/cancel")
    await e.drain()
    assert e.calls == ["ok@two.com"]
    assert (await e.rows(b))[0]["ev_action"] == "send"
    assert (await e.http.delete(f"/v1/jobs/{a}")).status_code == 204


async def test_twenty_thousand_rows(env):
    e = env(max_per_day=1)
    text = "name,email\n" + "".join(f"n{i},p{i}@c{i % 6000}.com\n" for i in range(20_000))
    t = time.time(); job = await e.upload(text); up = time.time() - t
    for r in e.db.all("SELECT email FROM emails WHERE stage='new' LIMIT 20000"):
        await e.engine.triage(r["email"])
    t = time.time(); await e.http.get("/v1/jobs"); poll = time.time() - t
    t = time.time(); e.engine.pick(); pick = time.time() - t
    t = time.time(); rows = await e.rows(job); down = time.time() - t
    print(f"upload {up:.2f}s, status poll {poll:.2f}s, pick {pick:.4f}s, download {down:.2f}s")
    assert len(rows) == 20_000 and up < 15 and poll < 2 and pick < 0.2
