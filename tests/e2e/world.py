"""A pretend internet: a DNS server and mail servers whose correct answers we know.

Domains are generated from a seed. The kind of each domain decides how its mail server behaves.
Needs root (ports 53 and 25 on loopback). Used by run.py; never point it at anything real.
"""
import asyncio
import random
import re

import dns.flags
import dns.message
import dns.rcode
import dns.rrset

KINDS = {  # share of domains
    "normal": 34, "google": 14, "microsoft": 12, "catch_all": 25, "greylist": 5,
    "down": 3, "nxdomain": 3, "null_mx": 2, "no_mail": 2,
}
IP = {"normal": "127.0.1.1", "catch_all": "127.0.1.2", "greylist": "127.0.1.3", "down": "127.0.1.9",
      "google": "127.0.1.4", "microsoft": "127.0.1.5"}


class World:
    def __init__(self, domains=2500, seed=7):
        rnd = random.Random(seed)
        kinds, weights = zip(*KINDS.items())
        self.kind = {f"company{i:04}.com": rnd.choices(kinds, weights)[0] for i in range(domains)}
        self.kind["ourteam.com"] = "google"            # where the canaries live
        self.rnd = rnd
        self.seen: set[str] = set()                    # greylisting memory
        self.blocked = False                           # when on, big providers refuse our IP with 5.7.1
        self.connections = 0
        self.rcpts = 0

    def expected(self, email):
        """(status, reasons we accept)"""
        local, domain = email.split("@")
        k = self.kind.get(domain, "nxdomain")
        if k == "nxdomain": return "invalid", {"no_domain"}
        if k == "null_mx": return "invalid", {"refuses_mail"}
        if k == "no_mail": return "invalid", {"no_mail_server"}
        if k == "down": return "unknown", {"timeout", "connection_failed"}
        if k == "catch_all": return "risky", {"catch_all"}
        if local.startswith("gone"): return "invalid", {"mailbox_not_found"}
        if local.startswith("full"): return "risky", {"full_inbox"}
        if local in ("info", "sales"): return "risky", {"role_account"}
        return "safe", {"mailbox_exists"}

    def make_emails(self, n):
        doms, out = [d for d in self.kind if d != "ourteam.com"], set()
        while len(out) < n:
            p = self.rnd.choices(["ok", "gone", "full", "info", "sales"], [78, 16, 2, 2, 2])[0]
            local = p if p in ("info", "sales") else f"{p}.{self.rnd.randrange(10**6)}"
            out.add(f"{local}@{self.rnd.choice(doms)}")
        return sorted(out, key=lambda _: self.rnd.random())

    # DNS ----------------------------------------------------------------
    def answer(self, wire):
        q = dns.message.from_wire(wire)
        r = dns.message.make_response(q)
        r.flags |= dns.flags.RA
        name = q.question[0].name
        text, rtype = name.to_text(omit_final_dot=True).lower(), q.question[0].rdtype
        add = lambda t, v: r.answer.append(dns.rrset.from_text(name, 60, "IN", t, v))
        if m := re.match(r"(?:mx\.)?kind-(\w+)\.net$|(aspmx)\.l\.google\.com$|.*(protection)\.outlook\.com$", text):
            k = m[1] or ("google" if m[2] else "microsoft")
            if rtype == 1: add("A", IP[k])
        elif text in self.kind:
            k = self.kind[text]
            if k == "nxdomain":
                r.set_rcode(dns.rcode.NXDOMAIN)
            elif rtype == 15 and k != "no_mail":
                add("MX", {"null_mx": "0 .", "google": "1 aspmx.l.google.com.",
                           "microsoft": f"0 {text.replace('.', '-')}.mail.protection.outlook.com."}.get(
                               k, f"10 mx.kind-{k}.net."))
        else:
            r.set_rcode(dns.rcode.NXDOMAIN)
        return r.to_wire()

    # SMTP ---------------------------------------------------------------
    def rcpt(self, email):
        self.rcpts += 1
        local, domain = email.lower().split("@")
        k = self.kind.get(domain)
        if self.blocked and k in ("google", "microsoft"):
            return "550 5.7.1 Service unavailable, Client host [203.0.113.9] blocked using Spamhaus"
        if k == "catch_all":
            return "250 2.1.5 OK"
        known = local.startswith(("ok.", "full.")) or local in ("info", "sales", "founder")
        if k == "greylist" and known and email not in self.seen:
            self.seen.add(email)
            return "450 4.7.1 Greylisted, please try again later"
        if local.startswith("full."):
            return "452 4.2.2 Mailbox full"
        return "250 2.1.5 OK" if known else "550 5.1.1 The email account that you tried to reach does not exist"

    async def serve(self, reader, writer):
        self.connections += 1
        say = lambda x: writer.write((x + "\r\n").encode())
        say("220 mx ESMTP")
        try:
            while line := (await reader.readline()).decode(errors="replace").strip():
                u = line.upper()
                if u.startswith(("EHLO", "HELO")): say("250 hello")
                elif u.startswith("RCPT"): say(self.rcpt(re.search(r"<(.+?)>", line)[1]))
                elif u.startswith("DATA"): raise AssertionError("tried to send a message")
                elif u.startswith("QUIT"): say("221 bye"); break
                else: say("250 OK")
                await writer.drain()
        except ConnectionError:
            pass
        writer.close()

    async def start(self):
        world = self

        class UDP(asyncio.DatagramProtocol):
            def connection_made(self, t): self.t = t
            def datagram_received(self, data, addr): self.t.sendto(world.answer(data), addr)

        await asyncio.get_running_loop().create_datagram_endpoint(UDP, ("127.0.0.1", 53))
        for k, ip in IP.items():
            if k != "down":
                await asyncio.start_server(self.serve, ip, 25, backlog=1000)
