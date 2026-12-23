"""The verification pipeline and the background worker.

An address moves through `emails.stage`:
  new   cheap checks: syntax, suppression list, history, typo, disposable, DNS, known catch-all
  smtp  waiting for a mailbox check through Reacher, slowly and with limits
  done  has a status, a reason and an expiry date
"""
import asyncio
import json
import logging
import time
from collections import Counter

from . import address, mx
from .config import Settings
from .db import DB
from .reacher import Reacher, ReacherDown, Verdict, interpret

log = logging.getLogger("verifier")
DAY = 86400


class Engine:
    def __init__(self, s: Settings, db: DB, reacher: Reacher, resolver=None, clock=time.time):
        self.s, self.db, self.reacher, self.resolver, self.clock = s, db, reacher, resolver, clock
        self.wake = asyncio.Event()
        self.busy: Counter[str] = Counter()          # checks in flight, per mail host
        self.last_start: dict[str, float] = {}       # last check start, per mail host
        self.inflight: set[str] = set()
        self.reacher_error: str | None = None
        self.tasks: list[asyncio.Task] = []

    # ---------------------------------------------------------------- queueing

    def enqueue(self, emails, priority=1, force=False):
        """Queue addresses that have no fresh result. Call inside or outside a transaction."""
        t = self.clock()
        self.db.c.executemany(
            """INSERT INTO emails(email, domain, stage, priority) VALUES(?,?,'new',?)
               ON CONFLICT(email) DO UPDATE SET stage='new', attempts=0, next_at=0, priority=excluded.priority
                 WHERE stage='done' AND (? OR expires_at < ?)""",
            [(e, address.split(e)[1], priority, force, t) for e in emails])
        if priority == 0:       # someone is waiting: jump the queue even if already in it
            self.db.c.executemany("UPDATE emails SET priority=0 WHERE email=? AND stage!='done'", [(e,) for e in emails])
        self.wake.set()

    def finish(self, email: str, v: Verdict, *, suggestion=None, via_smtp=False):
        ttl = {"safe": self.s.ttl_safe, "invalid": self.s.ttl_invalid, "risky": self.s.ttl_risky,
               "suppressed": 0}.get(v.status, self.s.ttl_unknown)
        t = self.clock()
        self.db.run(
            """UPDATE emails SET stage='done', status=?, reason=?, detail=?, suggestion=?, via_smtp=?,
                                 checked_at=?, expires_at=? WHERE email=?""",
            v.status, v.reason, v.detail, suggestion, int(via_smtp), t, t + ttl * DAY, email)

    def retry_later(self, email: str, v: Verdict, stage: str, via_smtp=False):
        """Try again on the schedule, then give up and report it as unknown."""
        n = self.db.val("SELECT attempts FROM emails WHERE email=?", email)
        if n is None:               # its job was cancelled while we were checking
            return
        if n >= len(self.s.retry_delays):
            return self.finish(email, v, via_smtp=via_smtp)
        self.db.run("UPDATE emails SET stage=?, attempts=attempts+1, next_at=?, detail=? WHERE email=?",
                    stage, self.clock() + self.s.retry_delays[n], v.detail or v.reason, email)

    # ------------------------------------------------------------ cheap checks

    async def triage(self, raw: str):
        """Settle an address without touching its mail server, or pass it on to the mailbox check."""
        email, problem = address.parse(raw)
        if problem:
            return self.finish(raw, Verdict("invalid", problem))
        local, domain = address.split(email)

        hit = self.db.one("SELECT reason FROM suppressions WHERE entry IN (?, ?)", email, "@" + domain)
        if hit:
            return self.finish(raw, Verdict("suppressed", hit["reason"]))
        since = time.strftime("%Y-%m-%d", time.gmtime(self.clock() - self.s.delivered_window * DAY))
        if self.db.one("SELECT 1 FROM events WHERE email=? AND type='delivered' AND day>=?", email, since):
            return self.finish(raw, Verdict("safe", "delivered_recently"))
        if domain in address.TYPOS:
            return self.finish(raw, Verdict("risky", "likely_typo"), suggestion=f"{local}@{address.TYPOS[domain]}")
        if address.is_disposable(domain):
            return self.finish(raw, Verdict("risky", "disposable"))

        d = await self.domain_mx(domain)
        if d["mx_state"] == "error":
            return self.retry_later(raw, Verdict("unknown", "dns_error"), "new")
        if d["mx_state"] != "ok":
            return self.finish(raw, Verdict("invalid", d["mx_state"]))
        if d["catch_all_until"] > self.clock():
            return self.finish(raw, Verdict("risky", "catch_all"))
        self.db.run("UPDATE emails SET stage='smtp', host_key=? WHERE email=?",
                    mx.host_key(d["mx_host"], d["provider"]), raw)

    async def domain_mx(self, domain: str):
        row = self.db.one("SELECT * FROM domains WHERE domain=?", domain)
        if row and row["mx_state"] and row["mx_expires"] > self.clock():
            return row
        m = await mx.lookup(domain, self.resolver)
        ttl = 0 if m.state == "error" else (self.s.ttl_mx if m.state == "ok" else 1) * DAY
        self.db.run(
            """INSERT INTO domains(domain, mx_state, mx_host, provider, mx_expires) VALUES(?,?,?,?,?)
               ON CONFLICT(domain) DO UPDATE SET mx_state=excluded.mx_state, mx_host=excluded.mx_host,
                 provider=excluded.provider, mx_expires=excluded.mx_expires""",
            domain, m.state, m.host, m.provider, self.clock() + ttl)
        return self.db.one("SELECT * FROM domains WHERE domain=?", domain)

    async def triage_loop(self):
        while True:
            rows = self.db.all("""SELECT email, domain FROM emails WHERE stage='new' AND next_at<=?
                                  ORDER BY priority, rowid LIMIT 400""", self.clock())
            if not rows:
                await self.sleep_until_woken(1)
                continue
            # One lookup per domain, 20 domains at a time.
            by_domain: dict[str, list[str]] = {}
            for r in rows:
                by_domain.setdefault(r["domain"], []).append(r["email"])
            gate = asyncio.Semaphore(20)

            async def one(emails):
                async with gate:
                    for e in emails:
                        await self.triage(e)

            await asyncio.gather(*(one(v) for v in by_domain.values()))
            self.wake.set()
            await asyncio.sleep(0)

    async def sleep_until_woken(self, seconds):
        self.wake.clear()
        try:
            await asyncio.wait_for(self.wake.wait(), seconds)
        except asyncio.TimeoutError:
            pass

    # ---------------------------------------------------------- mailbox checks

    def budget(self) -> tuple[int, float | None]:
        """(checks we may start now, when the next one becomes possible if that is 0)"""
        t = self.clock()
        minute = self.db.val("SELECT count(*) FROM probes WHERE at>?", t - 60) + len(self.inflight)
        day = self.db.val("SELECT count(*) FROM probes WHERE at>?", t - DAY) + len(self.inflight)
        left = min(self.s.max_per_minute - minute, self.s.max_per_day - day, self.s.concurrency - len(self.inflight))
        if left > 0:
            return left, None
        if day >= self.s.max_per_day:
            return 0, (self.db.val("SELECT min(at) FROM probes WHERE at>?", t - DAY) or t) + DAY
        return 0, None

    def host_ready(self, key: str) -> bool:
        big = key in mx.BIG
        gap = self.s.big_host_gap if big else self.s.small_host_gap
        limit = self.s.big_host_concurrency if big else 1
        return self.busy[key] < limit and self.clock() - self.last_start.get(key, 0) >= gap

    def pick(self):
        """Next address whose mail host we aren't already bothering."""
        for r in self.db.all("""SELECT email, domain, host_key FROM emails WHERE stage='smtp' AND next_at<=?
                                ORDER BY priority, next_at, rowid LIMIT 1000""", self.clock()):
            if r["email"] not in self.inflight and self.host_ready(r["host_key"]):
                return r
        return None

    async def smtp_loop(self):
        while True:
            if self.paused() or not self.db.one(
                    "SELECT 1 FROM emails WHERE stage='smtp' AND next_at<=? LIMIT 1", self.clock()):
                await self.sleep_until_woken(1)
                continue
            if self.canary_due() and not self.inflight:
                await self.run_canaries()
                continue
            if self.canary_due() or self.budget()[0] <= 0 or not (r := self.pick()):
                await asyncio.sleep(0.2)
                continue
            self.inflight.add(r["email"])
            self.busy[r["host_key"]] += 1
            self.last_start[r["host_key"]] = self.clock()
            t = asyncio.create_task(self.check_mailbox(r["email"], r["domain"], r["host_key"]))
            t.add_done_callback(lambda t: t.exception() and log.error("check failed", exc_info=t.exception()))

    async def probe(self, email: str, domain: str) -> Verdict:
        """One real check through Reacher, counted against the limits."""
        d = self.db.one("SELECT provider FROM domains WHERE domain=?", domain)
        data = await self.reacher.check(email)
        retry = bool(self.db.val("SELECT attempts FROM emails WHERE email=?", email))
        v = interpret(data, role=address.is_role(address.split(email)[0]), provider=d and d["provider"])
        self.db.run("INSERT INTO probes(at, domain, outcome, retry) VALUES(?,?,?,?)", self.clock(), domain, v.outcome, retry)
        self.reacher_error = None
        return v

    async def check_mailbox(self, email, domain, key):
        try:
            v = await self.probe(email, domain)
            if v.reason == "catch_all":
                self.mark_catch_all(domain)
            if v.reason in self.HOST_PROBLEMS:
                self.retry_domain(email, domain, v)
            elif v.status == "unknown":
                self.retry_later(email, v, "smtp", via_smtp=True)
            else:
                self.finish(email, v, via_smtp=True)
            self.health_check()
        except ReacherDown as e:
            # Not the address's fault: leave it queued and try again shortly.
            self.reacher_error = str(e)
            log.warning("%s", e)
            self.db.run("UPDATE emails SET next_at=? WHERE email=?", self.clock() + 60, email)
            await asyncio.sleep(5)
        finally:
            self.inflight.discard(email)
            self.busy[key] -= 1

    # These say something about the mail server, not the address.
    HOST_PROBLEMS = {"timeout", "connection_failed", "ip_blocked", "reverse_dns"}

    def retry_domain(self, email, domain, v: Verdict):
        """The server itself is the problem, so postpone everyone there instead of knocking for each one."""
        others = self.db.all("SELECT email FROM emails WHERE domain=? AND stage='smtp'", domain)
        for r in others:
            if r["email"] == email or r["email"] not in self.inflight:
                self.retry_later(r["email"], v, "smtp", via_smtp=True)

    def mark_catch_all(self, domain):
        """Every other address there would get the same answer, so don't ask again."""
        t = self.clock()
        self.db.run("UPDATE domains SET catch_all_until=? WHERE domain=?", t + self.s.ttl_catch_all * DAY, domain)
        self.db.run("""UPDATE emails SET stage='done', status='risky', reason='catch_all', via_smtp=0,
                       checked_at=?, expires_at=? WHERE domain=? AND stage='smtp'""",
                    t, t + self.s.ttl_risky * DAY, domain)

    # ------------------------------------------------------------ self-defence
    #
    # A blocked IP doesn't always look like an error. Reacher reads any "5.7.1" rejection as
    # "no such mailbox", but servers also use that code to refuse a blocked sender. So a block can
    # turn good addresses into "invalid". We watch for that shape, ask addresses we know exist
    # (canaries), and on failure pause and throw away the suspect results.

    def paused(self) -> str | None:
        return self.db.get_meta("paused")

    def pause(self, why: str):
        log.error("paused: %s", why)
        self.db.set_meta("paused", why)

    def resume(self):
        self.db.set_meta("paused", None)
        self.db.set_meta("window_start", self.clock())
        self.db.set_meta("canary_wanted", "1")      # prove the IP works before trusting it again
        self.wake.set()

    def health_check(self):
        if self.paused():
            return
        start = float(self.db.get_meta("window_start", 0))
        # First attempts only: retries of dead servers bunch up at the end of a list and would look like a block.
        w = self.db.all("SELECT domain, outcome FROM probes WHERE at>? AND retry=0 ORDER BY id DESC LIMIT 40", start)
        n = Counter(r["outcome"] for r in w)
        # Count domains as well as checks, so one dead company server can't stop everything.
        blocked_domains = len({r["domain"] for r in w if r["outcome"] == "blocked"})
        silent_domains = len({r["domain"] for r in w if r["outcome"] in ("unknown", "blocked")})
        invalid_domains = len({r["domain"] for r in w if r["outcome"] == "invalid"})
        if blocked_domains >= 5:
            self.pause(f"{blocked_domains} different mail servers refused our IP. "
                       "Run the preflight check and look the IP up on check.spamhaus.org.")
        elif len(w) >= 20 and n["unknown"] + n["blocked"] >= len(w) * 0.5 and silent_domains >= 8:
            self.pause("Half of recent checks got no usable answer. Port 25 or the IP's reputation may be the cause.")
        elif len(w) >= 30 and n["invalid"] >= len(w) * 0.6 and invalid_domains >= 8:
            if self.s.canaries:
                if float(self.db.get_meta("canary_ok_at", 0)) < (self.db.val(
                        "SELECT min(at) FROM (SELECT at FROM probes ORDER BY id DESC LIMIT 40)") or 0):
                    self.db.set_meta("canary_wanted", "1")
            elif not self.db.get_meta("invalid_spike_ok"):
                self.pause("Most recent checks came back invalid. That is either a very old list, or our IP is being "
                           "refused. Check a few by hand, then resume. Setting CANARY_EMAILS makes this automatic.")
                self.db.set_meta("invalid_spike_ok", "1")     # ask once, then trust the operator's resume

    def canary_due(self) -> bool:
        if not self.s.canaries:
            return False
        ok_at = float(self.db.get_meta("canary_ok_at", 0))
        return (self.db.get_meta("canary_wanted") is not None or self.clock() - ok_at > self.s.canary_max_age
                or self.db.val("SELECT count(*) FROM probes WHERE at>?", ok_at) >= self.s.canary_every)

    async def run_canaries(self):
        verdicts = {}
        try:
            for email in self.s.canaries:
                await self.domain_mx(address.split(email)[1])
                verdicts[email] = await self.probe(email, address.split(email)[1])
        except ReacherDown as e:
            self.reacher_error = str(e)
            await asyncio.sleep(5)
            return
        self.db.set_meta("canary_result", json.dumps({e: v.reason for e, v in verdicts.items()}))
        failed = [e for e, v in verdicts.items() if v.status == "invalid" or v.reason == "ip_blocked"]
        if failed:
            n = self.discard_suspect_results()
            self.pause(f"Known-good address {failed[0]} came back as '{verdicts[failed[0]].reason}', so our IP is "
                       f"probably blocked. {n} recent 'invalid' results were discarded and will be re-checked.")
        elif all(v.status == "unknown" and v.reason != "greylisted" for v in verdicts.values()):
            self.pause("None of the known-good addresses gave a usable answer. Check that port 25 is open.")
        else:
            self.db.set_meta("canary_ok_at", self.clock())
            self.db.set_meta("canary_wanted", None)

    def discard_suspect_results(self) -> int:
        """Re-queue mailbox-level 'invalid' results found since the canaries last passed."""
        since = max(float(self.db.get_meta("canary_ok_at", 0)), self.clock() - DAY)
        with self.db.tx():
            self.db.run("""UPDATE job_rows SET status=NULL, reason=NULL, checked_at=NULL WHERE email IN
                           (SELECT email FROM emails WHERE stage='done' AND status='invalid' AND via_smtp=1 AND checked_at>?)
                           AND checked_at>?""", since, since)
            self.db.run("""UPDATE jobs SET finished_at=NULL WHERE finished_at IS NOT NULL AND cancelled=0 AND id IN
                           (SELECT DISTINCT job_id FROM job_rows WHERE status IS NULL)""")
            return self.db.run("""UPDATE emails SET stage='smtp', attempts=0, next_at=0
                                  WHERE stage='done' AND status='invalid' AND via_smtp=1 AND checked_at>?""", since)

    # ------------------------------------------------------------ housekeeping

    def close_finished_jobs(self):
        for j in self.db.all("SELECT id FROM jobs WHERE finished_at IS NULL AND cancelled=0"):
            if self.db.one("""SELECT 1 FROM job_rows r JOIN emails e ON e.email=r.email
                              WHERE r.job_id=? AND r.status IS NULL AND e.stage!='done' LIMIT 1""", j["id"]):
                continue
            with self.db.tx():
                self.db.run("""UPDATE job_rows SET (status, reason, suggestion, checked_at) =
                                 (SELECT status, reason, suggestion, checked_at FROM emails WHERE emails.email=job_rows.email)
                               WHERE job_id=? AND status IS NULL AND email IS NOT NULL""", j["id"])
                self.db.run("UPDATE jobs SET finished_at=? WHERE id=?", self.clock(), j["id"])

    def purge(self):
        t = self.clock()
        self.db.run("DELETE FROM jobs WHERE created_at<? AND (finished_at IS NOT NULL OR cancelled=1)",
                    t - self.s.job_retention_days * DAY)
        self.db.run("DELETE FROM probes WHERE at<?", t - 7 * DAY)
        # Expired results nobody refers to any more: don't keep personal data around.
        self.db.run("""DELETE FROM emails WHERE stage='done' AND expires_at<? AND NOT EXISTS
                       (SELECT 1 FROM job_rows r WHERE r.email=emails.email)""", t - 7 * DAY)

    async def housekeeping_loop(self):
        last_purge = 0.0
        while True:
            self.close_finished_jobs()
            if self.clock() - last_purge > 3600:
                self.purge()
                last_purge = self.clock()
            await asyncio.sleep(1)

    # --------------------------------------------------------------- lifecycle

    async def _forever(self, loop):
        while True:
            try:
                await loop()
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("%s crashed, restarting", loop.__name__)
                await asyncio.sleep(2)

    def start(self):
        self.tasks = [asyncio.create_task(self._forever(x))
                      for x in (self.triage_loop, self.smtp_loop, self.housekeeping_loop)]

    async def stop(self):
        for t in self.tasks:
            t.cancel()
        await asyncio.gather(*self.tasks, return_exceptions=True)

    def status(self) -> dict:
        t = self.clock()
        canary = json.loads(self.db.get_meta("canary_result", "null")) or {}
        _, resumes = self.budget()
        q = dict(self.db.all("SELECT stage, count(*) FROM emails WHERE stage!='done' GROUP BY stage"))
        return {
            "paused": self.paused(),
            "reacher_error": self.reacher_error,
            "waiting_cheap_checks": q.get("new", 0),
            "waiting_mailbox_check": q.get("smtp", 0),
            "checks_last_24h": self.db.val("SELECT count(*) FROM probes WHERE at>?", t - DAY),
            "max_per_day": self.s.max_per_day,
            "daily_limit_until": resumes,
            "last_24h": dict(self.db.all("SELECT outcome, count(*) FROM probes WHERE at>? GROUP BY outcome", t - DAY)),
            "canaries": {"configured": len(self.s.canaries), "last_ok_at": self.db.get_meta("canary_ok_at"),
                         "last_result": canary,
                         # A catch-all domain says yes to everything, so it can never reveal a block.
                         "useless": [e for e, why in canary.items() if why == "catch_all"]},
        }
