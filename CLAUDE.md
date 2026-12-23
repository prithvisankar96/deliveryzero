# Email verifier: notes for Claude Code

Self-hosted B2B email verifier. One FastAPI process + SQLite, with Reacher (Rust, separate container) doing SMTP.
Sized for about 20,000 addresses a month on one IP. Read README.md for what users see.

## Commands

```bash
pip install -r requirements-dev.txt
pytest -q                    # fast, no network
python -m tests.demo         # the real UI with made-up answers, http://127.0.0.1:8000
docker compose up -d --build
docker compose exec app python -m app.preflight
```

End-to-end, against the real Reacher binary and a pretend internet (Linux, root, ports 25 and 53 free on loopback):

```bash
git clone --branch v0.11.11 https://github.com/reacherhq/check-if-email-exists ../reacher
(cd ../reacher && SQLX_OFFLINE=true cargo build --bin reacher_backend)
sudo REACHER_BIN=$PWD/../reacher/target/debug/reacher_backend REACHER_CWD=$PWD/../reacher/backend \
  "$(which python)" -m tests.e2e.run 6000
```

Run it after changing `engine.py`, `reacher.py`, the Reacher tag, or any `RCH__` variable. Reacher exits at startup on a
config value it can't parse. For example, `RCH__OVERRIDES__*__SMTP_TIMEOUT__SECS` can't be set from the environment.

## Map

| File | Job |
|---|---|
| `app/engine.py` | Pipeline (`new` → `smtp` → `done`), queue, limits, retries, self-defence. Start here |
| `app/db.py` | Schema, and the `ACTION` SQL that turns status + history into send/review/skip |
| `app/reacher.py` | HTTP client, and `interpret()`: Reacher's JSON → our status and reason |
| `app/address.py`, `app/mx.py`, `app/csvio.py` | Parsing and lists; DNS and provider detection; CSV in and out |
| `app/main.py` | API routes. `app/static/` is the page: plain JS, no build step |
| `app/preflight.py`, `app/calibrate.py` | Command-line checks of the server and of accuracy |

## Rules that aren't obvious

- **Never report a good address as invalid because our IP is blocked.** Reacher reads any `5.7.1` rejection as "no such
  mailbox", but servers also use it to refuse blocked senders. Canaries, `health_check()` and
  `discard_suspect_results()` exist for this. Don't simplify them away.
- `health_check()` counts first attempts only. Retries bunch up at the end of a list and look like a block.
- One process, one event loop, one SQLite connection. Never `await` inside `with db.tx()`. Don't add uvicorn workers.
- The action is computed when read, in SQL, so importing history changes old downloads too. Keep that logic in `ACTION` only.
- Suppressions always win, including over saved results and finished jobs.
- `ReacherDown` means "says nothing about the address": it must not use up a retry.
- Every probe opens a connection to a stranger's mail server. Don't raise the default limits, and never send `DATA`.
- New reason codes also need a label in `REASONS` in `app/static/app.js`.

## Not built yet

- Pulling bounces automatically from a sending tool (for now: CSV import or `POST /v1/history`)
- A paid verifier's API as a second opinion for `review` rows
- User accounts (there is one shared API key), alerts by email or Slack when checks pause
