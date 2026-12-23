"""Made-up Reacher answers, used by the unit tests and by the demo.

The answer depends on the address: gone.* doesn't exist, full.* is full, *@*catchall* is catch-all,
slow.* times out, blocked.* looks like a blocklisted IP, everything else exists.
"""


def answer(email: str) -> dict:
    local, _, domain = email.partition("@")
    d = dict(can_connect_smtp=True, has_full_inbox=False, is_catch_all="catchall" in domain,
             is_deliverable=not local.startswith("gone") and not local.startswith("full"), is_disabled=False)
    d["has_full_inbox"] = local.startswith("full")
    if local.startswith("slow"):
        d = {"error": {"type": "Timeout", "message": {"secs": 45, "nanos": 0}}}
    if local.startswith("blocked"):
        d = {"error": {"type": "AsyncSmtpError", "message": "permanent: listed on zen.spamhaus.org"},
             "description": "IpBlacklisted"}
    return {"input": email, "is_reachable": "unknown", "misc": {}, "mx": {"accepts_mail": True, "records": []},
            "smtp": d, "syntax": {"is_valid_syntax": True}}
