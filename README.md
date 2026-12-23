# Email verifier

A self-hosted email list verifier. Upload a CSV, get it back with **send**, **review** or **skip** on every row.
Built for B2B lists of up to about 20,000 addresses a month on one small server.

It runs [Reacher](https://github.com/reacherhq/check-if-email-exists) (MIT licence) for the mail server
conversation. Around it, this app adds the queue, limits, saved results, catch-all handling, your own bounce history,
and protection against a blocked IP.

## Try it on your laptop first

No server, Docker or port 25 needed. The answers are made up.

```bash
python3 -m venv .venv && . .venv/bin/activate      # Python 3.12 or newer
pip install -r requirements-dev.txt
python -m tests.demo
```

Open http://127.0.0.1:8000 and sign in with `demo-key-demo-key-demo-key`.

## Put it on a server

**1. Get a server** with 1-2 GB of memory, an x86 (amd64) processor and **outbound port 25 open**.
Reacher's image isn't published for ARM. Ask the host about port 25 before you pay, and tell them what it's for.

**2. Set up DNS.** Use a domain you *don't* send campaigns from. With `verify.yourdomain.com` and the server's IP:

| What | Where | Value |
|---|---|---|
| A record | your DNS | `verify.yourdomain.com` → the IP |
| Reverse DNS | hosting control panel | the IP → `verify.yourdomain.com` |
| SPF (TXT) | your DNS, on `verify.yourdomain.com` | `v=spf1 ip4:THE.IP -all` |

**3. Install.** On the server, with Docker installed:

```bash
./setup.sh                 # creates .env and generates the secrets
nano .env                  # set HELLO_NAME, FROM_EMAIL, CANARY_EMAILS; start MAX_PER_DAY at 500
docker compose up -d --build
docker compose exec app python -m app.preflight
```

Fix whatever preflight reports before checking a real list.

**4. Open it** through an SSH tunnel: `ssh -L 8000:127.0.0.1:8000 you@server`, then http://127.0.0.1:8000.
The key is the `API_KEY` line in `.env`. To put it on the public internet with HTTPS instead, point another hostname at
the server, set `APP_DOMAIN`, and run `docker compose --profile public up -d`.

**5. Measure it.** Make a CSV with `email` and `expected` (`valid` or `invalid`) from recent replies and hard bounces:

```bash
docker compose exec -T app python -m app.calibrate < labelled.csv
```

## What the answers mean

| Action | When |
|---|---|
| **send** | The mailbox exists, or you reached it recently, or it's catch-all and your own history there is good |
| **review** | Catch-all without enough history, shared inbox (`info@`), full inbox, likely typo, or no clear answer after 4 tries |
| **skip** | No such mailbox or domain, disposable, bounced before, unsubscribed, or on your skip list |

Downloads keep your columns and add `ev_action`, `ev_status`, `ev_reason`, `ev_suggestion`, `ev_provider`,
`ev_duplicate` and `ev_checked_at`.

**Catch-all domains** accept every address, so no probe can tell whether a mailbox exists. After each campaign, import
your bounces and deliveries. Once 5 or more addresses at a domain have history, at most 2% bounced means *send* and 10%
or more means *skip*. You can change these numbers in `.env`.

## Limits and speed

The default is 20 mailbox checks a minute and 2,000 in any 24 hours, so 20,000 new addresses uploaded at once take up to
10 days. Spread over a month that's about 670 a day. Saved results, bad domains and known catch-all domains don't use the
allowance. After two or three clean weeks you can try `MAX_PER_DAY=5000`. Going faster risks the IP's reputation.

## When checks pause

The app stops itself when several mail servers refuse the IP, when half of new checks get no answer, or when a canary
address you know exists comes back as missing. In the last case it also discards the recent "invalid" results and checks
them again later. Run preflight, look the IP up on https://check.spamhaus.org, fix the cause, then press Resume.

## API

Send the header `X-API-Key`. Interactive docs are at `/docs`.

| | |
|---|---|
| `POST /v1/verify` `{"email": "a@b.com"}` | Check one address. Answers 202 and `pending` if it takes longer than `wait` seconds |
| `GET /v1/results/{email}` | Saved result |
| `POST /v1/jobs` (file, optional `email_column`) | Upload a list |
| `GET /v1/jobs`, `GET /v1/jobs/{id}` | Progress |
| `GET /v1/jobs/{id}/download?action=send&keep_duplicates=false` | Results so far |
| `POST /v1/jobs/{id}/cancel`, `DELETE /v1/jobs/{id}` | Stop or delete |
| `POST /v1/history` (file, optional `type`) | Import deliveries, bounces, unsubscribes, complaints |
| `POST /v1/suppressions` `{"entries": ["a@b.com", "@rival.com"]}` | Never send to these |
| `GET /v1/status`, `POST /v1/resume` | Health, and continuing after a pause |

## Looking after it

- **Back up**: `docker compose exec app python -c "import sqlite3; sqlite3.connect('/data/verifier.db').backup(sqlite3.connect('/data/backup.db'))"`,
  then `docker compose cp app:/data/backup.db .`
- **Update Reacher**: change the tag in `docker-compose.yml`, then run the end-to-end test in `CLAUDE.md`.
- **Update the disposable list**: replace `app/data/disposable_domains.txt` with the current
  [blocklist](https://github.com/disposable-email-domains/disposable-email-domains) (public domain) and rebuild.
- **Privacy**: uploaded lists are deleted after 30 days, and unused results after they expire. The skip list and history are kept.

A "send" means the mailbox exists. It doesn't mean the person agreed to hear from you. Check only lists you have a
legitimate reason to email.
