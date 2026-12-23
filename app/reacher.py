"""Client for the Reacher backend, and the translation of its answer into ours."""
from dataclasses import dataclass

import httpx

from .config import Settings


class ReacherDown(Exception):
    """Reacher can't be used right now. Says nothing about the address."""


@dataclass
class Verdict:
    status: str           # safe | risky | invalid | unknown
    reason: str
    detail: str | None = None

    @property
    def outcome(self) -> str:
        """Coarse class used by the health checks."""
        if self.reason in ("ip_blocked", "reverse_dns"):
            return "blocked"
        return {"invalid": "invalid", "unknown": "unknown"}.get(self.status, "ok")


def interpret(data: dict, *, role: bool, provider: str | None) -> Verdict:
    mx = data.get("mx") or {}
    smtp = data.get("smtp") or {}
    if not (data.get("syntax") or {}).get("is_valid_syntax", True):
        return Verdict("invalid", "bad_syntax")
    if mx.get("error"):
        return Verdict("unknown", "dns_error")
    if mx.get("accepts_mail") is False:
        return Verdict("invalid", "no_mail_server")

    if err := smtp.get("error"):
        msg = err.get("message") if isinstance(err, dict) else err
        kind = err.get("type") if isinstance(err, dict) else ""
        text = str(msg)[:300]
        low = text.lower()
        if smtp.get("description") == "IpBlacklisted":
            return Verdict("unknown", "ip_blocked", text)
        if smtp.get("description") == "NeedsRDNS":
            return Verdict("unknown", "reverse_dns", text)
        if any(w in low for w in ("greylist", "graylist", "grey-list", "gray-list", "postgrey")):
            return Verdict("unknown", "greylisted", text)
        if kind == "Timeout" or "timed out" in low:
            return Verdict("unknown", "timeout", text)
        if kind in ("IOError", "Socks5") or low.startswith("io:"):
            return Verdict("unknown", "connection_failed", text)
        return Verdict("unknown", "temporary_failure" if "transient" in low else "unclear_reply", text)

    if smtp.get("is_catch_all"):
        return Verdict("risky", "catch_all")
    if smtp.get("has_full_inbox"):
        return Verdict("risky", "full_inbox")
    if smtp.get("is_disabled"):
        return Verdict("invalid", "mailbox_disabled")
    if not smtp.get("can_connect_smtp", True):
        return Verdict("unknown", "connection_failed")
    if not smtp.get("is_deliverable"):
        return Verdict("invalid", "mailbox_not_found")
    if provider == "yahoo":
        return Verdict("risky", "provider_accepts_all")   # Yahoo says yes now, bounces later
    if role:
        return Verdict("risky", "role_account")
    return Verdict("safe", "mailbox_exists")


class Reacher:
    def __init__(self, s: Settings, transport: httpx.AsyncBaseTransport | None = None):
        headers = {"x-reacher-secret": s.reacher_secret} if s.reacher_secret else {}
        self.http = httpx.AsyncClient(
            base_url=s.reacher_url, headers=headers, transport=transport, trust_env=False,
            timeout=httpx.Timeout(s.reacher_timeout, connect=10),
        )

    async def check(self, email: str) -> dict:
        try:
            r = await self.http.post("/v1/check_email", json={"to_email": email})
        except httpx.ReadTimeout:
            return {"smtp": {"error": {"type": "Timeout", "message": "no answer from Reacher in time"}}}
        except httpx.HTTPError as e:
            raise ReacherDown(f"can't reach Reacher ({type(e).__name__})") from e
        if r.status_code == 429:
            raise ReacherDown("Reacher's own rate limit was hit")
        if r.status_code != 200:
            raise ReacherDown(f"Reacher answered HTTP {r.status_code}")
        try:
            return r.json()
        except ValueError as e:
            raise ReacherDown("Reacher sent something that isn't JSON") from e

    async def version(self) -> str | None:
        try:
            r = await self.http.get("/version", timeout=5)
            return r.json().get("version") if r.status_code == 200 else None
        except (httpx.HTTPError, ValueError):
            return None

    async def close(self):
        await self.http.aclose()
