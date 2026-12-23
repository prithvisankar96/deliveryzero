"""How accurate is it for us? Compare against addresses whose true state you know.

  docker compose exec -T app python -m app.calibrate < labelled.csv

labelled.csv needs an email column and an `expected` column with valid or invalid.
Good sources: people who replied recently (valid) and hard bounces (invalid). A few hundred is plenty.
Don't import those same addresses as history first, or you'd only be testing the memory.
"""
import csv
import io
import os
import sys
import time

import httpx

from . import csvio


def main():
    data = sys.stdin.buffer.read()
    header, rows = csvio.read(data, 10_000)
    low = [h.lower().strip() for h in header]
    if "expected" not in low:
        sys.exit("The file needs a column called 'expected' with valid or invalid.")
    with httpx.Client(base_url=os.environ.get("APP_URL", "http://127.0.0.1:8000"),
                      headers={"X-API-Key": os.environ["API_KEY"]}, timeout=60, trust_env=False) as c:
        r = c.post("/v1/jobs", files={"file": ("calibration.csv", data)})
        if r.status_code != 201:
            sys.exit(r.json().get("detail", r.text))
        job = r.json()
        while job["state"] == "running":
            print(f"\r{job['total'] - job['pending']}/{job['total']} checked", end="", file=sys.stderr, flush=True)
            time.sleep(5)
            job = c.get(f"/v1/jobs/{job['id']}").json()
        out = c.get(f"/v1/jobs/{job['id']}/download").text.lstrip("\ufeff")
    print(file=sys.stderr)
    table, count = {}, {"valid": 0, "invalid": 0}
    col = low.index("expected")
    for row in list(csv.reader(io.StringIO(out)))[1:]:
        truth, action = row[col].strip().lower(), row[len(header)]
        if truth in count:
            count[truth] += 1
            table[truth, action] = table.get((truth, action), 0) + 1
    get = lambda t, a: table.get((t, a), 0)
    print(f"{'':10}{'send':>8}{'review':>8}{'skip':>8}")
    for t in ("valid", "invalid"):
        print(f"{t:10}{get(t, 'send'):8}{get(t, 'review'):8}{get(t, 'skip'):8}")
    sent = get("valid", "send") + get("invalid", "send")
    if sent:
        print(f"\nOf the addresses it says to send to, {100 * get('invalid', 'send') / sent:.1f}% were bad (your bounce rate).")
    if count["valid"]:
        print(f"Of the good addresses, {100 * get('valid', 'skip') / count['valid']:.1f}% were wrongly skipped.")


if __name__ == "__main__":
    main()
