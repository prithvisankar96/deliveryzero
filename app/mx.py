"""Does the domain accept mail, and who runs its mail server?"""
from dataclasses import dataclass

import dns.asyncresolver
import dns.exception
import dns.resolver

# (part of the MX hostname, provider). Order matters: first match wins.
PROVIDERS = [
    (".olc.protection.outlook.com", "microsoft_consumer"),
    (".mail.protection.outlook.com", "microsoft"), (".mx.microsoft", "microsoft"),
    ("google.com", "google"), ("googlemail.com", "google"),
    ("pphosted.com", "proofpoint"), ("ppe-hosted.com", "proofpoint"),
    ("mimecast", "mimecast"), ("barracudanetworks.com", "barracuda"), ("iphmx.com", "cisco"),
    ("messagelabs.com", "symantec"), ("hornetsecurity.com", "hornet"), ("trendmicro", "trendmicro"),
    ("yahoodns.net", "yahoo"), ("zoho", "zoho"), ("secureserver.net", "godaddy"),
    ("emailsrvr.com", "rackspace"), ("icloud.com", "icloud"),
]
BIG = {"google", "microsoft", "microsoft_consumer", "proofpoint", "mimecast", "yahoo", "zoho"}


@dataclass
class MX:
    state: str               # ok | no_domain | no_mail_server | refuses_mail | error
    host: str | None = None
    provider: str | None = None


def provider_of(host: str) -> str:
    host = "." + host.lower().rstrip(".")
    return next((name for part, name in PROVIDERS if part in host), "other")


def host_key(host: str, provider: str) -> str:
    """What we throttle on: the provider if it's a known one, else the mail host's domain."""
    return provider if provider != "other" else ".".join(host.rstrip(".").split(".")[-2:])


async def lookup(domain: str, resolver: dns.asyncresolver.Resolver | None = None) -> MX:
    r = resolver or dns.asyncresolver.get_default_resolver()
    try:
        answer = await r.resolve(domain, "MX", lifetime=10)
        best = min(answer, key=lambda x: x.preference)
        host = str(best.exchange).rstrip(".").lower()
        if not host:                       # RFC 7505 "null MX"
            return MX("refuses_mail")
        return MX("ok", host, provider_of(host))
    except dns.resolver.NXDOMAIN:
        return MX("no_domain")
    except dns.resolver.NoAnswer:
        pass
    except dns.exception.DNSException:
        return MX("error")
    # No MX record: RFC 5321 says to fall back to the domain's own address.
    for rtype in ("A", "AAAA"):
        try:
            await r.resolve(domain, rtype, lifetime=10)
            return MX("ok", domain, "other")
        except (dns.resolver.NoAnswer, dns.resolver.NXDOMAIN):
            continue
        except dns.exception.DNSException:
            return MX("error")
    return MX("no_mail_server")
