"""Is this server set up so mail servers will answer honestly?

  docker compose run --rm app python -m app.preflight
"""
import asyncio
import os
import re
import sys

import dns.asyncresolver
import dns.exception
import dns.reversename

from .config import Settings
from .reacher import Reacher

PROBES = {"Google": "gmail-smtp-in.l.google.com", "Microsoft": "outlook-com.olc.protection.outlook.com"}
problems = 0


def say(level, text, fix=""):
    global problems
    problems += level == "FAIL"
    print(f"{level:4}  {text}" + (f"\n      -> {fix}" if fix else ""))


async def query(name, rtype):
    try:
        return [r.to_text().strip('"').rstrip(".") for r in await dns.asyncresolver.resolve(name, rtype, lifetime=8)]
    except dns.exception.DNSException:
        return []


async def greet(host, hello):
    """Connect, say EHLO, quit. Google's reply includes the IP it sees us coming from."""
    reader, writer = await asyncio.wait_for(asyncio.open_connection(host, 25), 10)
    try:
        async def reply():
            lines = []
            while True:
                line = (await asyncio.wait_for(reader.readline(), 10)).decode(errors="replace").strip()
                lines.append(line)
                if line[3:4] != "-":
                    return lines
        banner = await reply()
        writer.write(f"EHLO {hello}\r\n".encode())
        answer = await reply()
        writer.write(b"QUIT\r\n")
        return banner + answer
    finally:
        writer.close()


async def main():
    hello, sender = os.environ.get("HELLO_NAME", ""), os.environ.get("FROM_EMAIL", "")
    if not hello or not sender or "example.com" in hello + sender:
        say("FAIL", "HELLO_NAME and FROM_EMAIL still have example values", "Edit .env")
        return
    ip = None
    for who, host in PROBES.items():
        try:
            lines = await greet(host, hello)
        except (OSError, asyncio.TimeoutError):
            say("FAIL", f"Can't reach {who}'s mail server on port 25",
                "Your host is probably blocking outbound port 25. Ask them to open it.")
            continue
        if lines[-1].startswith("250"):
            say("OK", f"Port 25 is open and {who} talks to us")
        else:
            say("FAIL", f"{who} refused us: {lines[-1]}", "The IP may already have a bad reputation. Ask for another.")
        for line in lines:
            if m := re.search(r"at your service, \[([0-9a-f.:]+)\]", line):
                ip = m[1]
    forward = await query(hello, "A") + await query(hello, "AAAA")
    ip = ip or (forward[0] if forward else None)
    if not forward:
        say("FAIL", f"{hello} has no A record", "Point it at this server's IP.")
    elif ip in forward:
        say("OK", f"{hello} points to {ip}")
    else:
        say("FAIL", f"{hello} points to {forward[0]}, but we connect from {ip}", "Fix the A record.")
    if ip:
        ptr = await query(dns.reversename.from_address(ip).to_text(), "PTR")
        if hello.lower() in [p.lower() for p in ptr]:
            say("OK", f"Reverse DNS of {ip} is {hello}")
        else:
            say("FAIL", f"Reverse DNS of {ip} is {ptr[0] if ptr else 'not set'}, not {hello}",
                "Set it in your hosting control panel, usually under Networking or Reverse DNS.")
        if ":" not in ip:
            listed = await query(".".join(reversed(ip.split("."))) + ".zen.spamhaus.org", "A")
            if any(x.startswith("127.255.255.") for x in listed):
                say("WARN", "Spamhaus doesn't answer through this DNS resolver", f"Look up {ip} at https://check.spamhaus.org")
            elif listed:
                say("FAIL", f"{ip} is on a Spamhaus list ({', '.join(listed)})", f"See https://check.spamhaus.org/results/?query={ip}")
            else:
                say("OK", f"No Spamhaus listing found for {ip}")
    domain = sender.split("@")[-1]
    if any(t.lower().startswith("v=spf1") for t in await query(domain, "TXT")):
        say("OK", f"{domain} has an SPF record")
    else:
        say("WARN", f"{domain} has no SPF record", f'Add a TXT record: "v=spf1 ip4:{ip or "YOUR.IP"} -all"')
    if not (await query(domain, "MX") or await query(domain, "A")):
        say("FAIL", f"{domain} can't receive mail", "Some servers refuse senders on such domains. Add an MX record.")
    s = Settings()
    if s.canaries:
        say("OK", f"{len(s.canaries)} known-good address(es) configured")
    else:
        say("WARN", "CANARY_EMAILS is empty", "Without it, a blocked IP is noticed later and less reliably.")
    r = Reacher(s)
    v = await r.version()
    await r.close()
    say("OK", f"Reacher {v} is running") if v else say("FAIL", "Reacher isn't answering", "docker compose logs reacher")


if __name__ == "__main__":
    asyncio.run(main())
    print("\nReady." if not problems else f"\n{problems} thing(s) to fix before checking real lists.")
    sys.exit(bool(problems))
