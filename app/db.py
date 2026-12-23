"""SQLite storage. The whole app runs on one event-loop thread, so there is one connection."""
import os
import sqlite3
import time
from contextlib import contextmanager

from .config import Settings

SCHEMA = """
CREATE TABLE IF NOT EXISTS emails (
  email TEXT PRIMARY KEY,
  domain TEXT NOT NULL,
  stage TEXT NOT NULL,              -- new (cheap checks) -> smtp (mailbox check) -> done
  priority INTEGER NOT NULL DEFAULT 1,
  attempts INTEGER NOT NULL DEFAULT 0,
  next_at REAL NOT NULL DEFAULT 0,
  host_key TEXT,                    -- mail host we throttle on
  status TEXT, reason TEXT, suggestion TEXT, detail TEXT,
  via_smtp INTEGER NOT NULL DEFAULT 0,
  checked_at REAL, expires_at REAL
);
CREATE INDEX IF NOT EXISTS emails_queue ON emails(stage, priority, next_at);
CREATE INDEX IF NOT EXISTS emails_domain ON emails(domain, stage);

CREATE TABLE IF NOT EXISTS domains (
  domain TEXT PRIMARY KEY,
  mx_state TEXT, mx_host TEXT, provider TEXT, mx_expires REAL NOT NULL DEFAULT 0,
  catch_all_until REAL NOT NULL DEFAULT 0,
  delivered INTEGER NOT NULL DEFAULT 0,   -- distinct addresses, from imported history
  bounced INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS jobs (
  id TEXT PRIMARY KEY, filename TEXT, email_column TEXT, columns TEXT,
  total INTEGER, cancelled INTEGER NOT NULL DEFAULT 0,
  created_at REAL, finished_at REAL
);
CREATE TABLE IF NOT EXISTS job_rows (
  job_id TEXT NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
  row_no INTEGER NOT NULL, raw TEXT NOT NULL, email TEXT,
  duplicate INTEGER NOT NULL DEFAULT 0,
  -- filled in when the job finishes, so later re-checks don't change it
  status TEXT, reason TEXT, suggestion TEXT, checked_at REAL,
  PRIMARY KEY (job_id, row_no)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS job_rows_email ON job_rows(email);

CREATE TABLE IF NOT EXISTS events (
  email TEXT NOT NULL, domain TEXT NOT NULL, type TEXT NOT NULL, day TEXT NOT NULL,
  PRIMARY KEY (email, type, day)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS events_domain ON events(domain, type);

CREATE TABLE IF NOT EXISTS suppressions (
  entry TEXT PRIMARY KEY,           -- address, or @domain.com for a whole domain
  reason TEXT NOT NULL, created_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS probes (  -- one row per mailbox check, for limits and health
  id INTEGER PRIMARY KEY, at REAL NOT NULL, domain TEXT, outcome TEXT NOT NULL,
  retry INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS probes_at ON probes(at);

CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
"""

# The one place that turns a result into advice. Every reader goes through these two views.
ACTION = """
  CASE
    WHEN status IS NULL OR status IN ('pending', 'not_checked') THEN 'wait'
    WHEN status = 'safe' THEN 'send'
    WHEN status IN ('invalid', 'suppressed') THEN 'skip'
    WHEN reason = 'disposable' THEN 'skip'
    WHEN reason = 'catch_all' AND delivered + bounced >= {n}
         AND bounced * 100 <= {good} * (delivered + bounced) THEN 'send'
    WHEN reason = 'catch_all' AND delivered + bounced >= {n}
         AND bounced * 100 >= {bad} * (delivered + bounced) THEN 'skip'
    ELSE 'review'
  END AS action"""

# Suppressions are joined live, so an old download can't miss a later unsubscribe.
JOINS = """
  LEFT JOIN domains d ON d.domain = substr({k}, instr({k}, '@') + 1)
  LEFT JOIN suppressions x ON x.entry = (
    SELECT entry FROM suppressions WHERE entry IN ({k}, substr({k}, instr({k}, '@'))) ORDER BY entry DESC LIMIT 1)"""
EXTRA = "d.provider, COALESCE(d.delivered, 0) AS delivered, COALESCE(d.bounced, 0) AS bounced"

VIEWS = f"""
DROP VIEW IF EXISTS email_results;
CREATE VIEW email_results AS SELECT *, {ACTION} FROM (
  SELECT e.email, e.suggestion, e.detail, e.checked_at,
    CASE WHEN x.entry IS NOT NULL THEN 'suppressed' WHEN e.stage = 'done' THEN e.status ELSE 'pending' END AS status,
    CASE WHEN x.entry IS NOT NULL THEN x.reason WHEN e.stage = 'done' THEN e.reason END AS reason,
    {EXTRA}
  FROM emails e {JOINS.format(k="e.email")});

DROP VIEW IF EXISTS row_results;
CREATE VIEW row_results AS SELECT *, {ACTION} FROM (
  SELECT j.job_id, j.row_no, j.raw, j.email, j.duplicate,
    CASE WHEN x.entry IS NOT NULL THEN 'suppressed'
         WHEN j.status IS NOT NULL THEN j.status
         WHEN j.email IS NULL THEN 'invalid'
         WHEN e.stage = 'done' THEN e.status
         WHEN e.email IS NULL THEN 'not_checked'
         ELSE 'pending' END AS status,
    CASE WHEN x.entry IS NOT NULL THEN x.reason
         WHEN j.status IS NOT NULL THEN j.reason
         WHEN j.email IS NULL THEN 'blank'
         WHEN e.stage = 'done' THEN e.reason
         WHEN e.email IS NULL THEN 'cancelled' END AS reason,
    COALESCE(j.suggestion, e.suggestion) AS suggestion,
    COALESCE(j.checked_at, e.checked_at) AS checked_at,
    {EXTRA}
  FROM job_rows j LEFT JOIN emails e ON e.email = j.email {JOINS.format(k="j.email")});
"""


class DB:
    def __init__(self, s: Settings):
        folder = os.path.dirname(s.db_path)
        if folder:
            os.makedirs(folder, exist_ok=True)
        self.c = sqlite3.connect(s.db_path, isolation_level=None, check_same_thread=False)
        self.c.row_factory = sqlite3.Row
        for p in ("journal_mode=WAL", "synchronous=NORMAL", "foreign_keys=ON", "busy_timeout=5000"):
            self.c.execute(f"PRAGMA {p}")
        self.c.executescript(SCHEMA)
        self.c.executescript(VIEWS.format(n=s.history_min, good=s.history_good_pct, bad=s.history_bad_pct))

    def all(self, sql, *a):
        return self.c.execute(sql, a).fetchall()

    def one(self, sql, *a):
        return self.c.execute(sql, a).fetchone()

    def val(self, sql, *a):
        r = self.one(sql, *a)
        return r[0] if r else None

    def run(self, sql, *a):
        return self.c.execute(sql, a).rowcount

    @contextmanager
    def tx(self):
        """Never `await` inside this block: the connection is shared."""
        self.c.execute("BEGIN IMMEDIATE")
        try:
            yield self.c
        except BaseException:
            self.c.execute("ROLLBACK")
            raise
        self.c.execute("COMMIT")

    def get_meta(self, key, default=None):
        v = self.val("SELECT value FROM meta WHERE key=?", key)
        return default if v is None else v

    def set_meta(self, key, value):
        if value is None:
            self.run("DELETE FROM meta WHERE key=?", key)
        else:
            self.run("INSERT INTO meta VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", key, str(value))


def now() -> float:
    return time.time()
