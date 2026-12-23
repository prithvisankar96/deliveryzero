"""Cleaning and classifying an address without touching the network."""
import re
from pathlib import Path

from email_validator import EmailNotValidError, validate_email

ROLE = set("""abuse accounts accounting admin administrator billing booking bookings careers compliance
contact contactus customercare customerservice customersupport enquiries enquiry feedback finance hello
help helpdesk hostmaster hr info information inquiries inquiry invoices it jobs legal mail marketing media
newsletter no-reply noreply office operations orders partners payments postmaster pr press privacy
procurement purchasing reception recruitment sales security service support team webmaster""".split())

TYPOS = {
    "gmial.com": "gmail.com", "gmai.com": "gmail.com", "gamil.com": "gmail.com", "gnail.com": "gmail.com",
    "gmal.com": "gmail.com", "gmail.co": "gmail.com", "gmail.con": "gmail.com", "gmaill.com": "gmail.com",
    "gmail.cm": "gmail.com", "hotmial.com": "hotmail.com", "hotmal.com": "hotmail.com",
    "hotmail.con": "hotmail.com", "hotmai.com": "hotmail.com", "outlok.com": "outlook.com",
    "outloook.com": "outlook.com", "outlook.con": "outlook.com", "yaho.com": "yahoo.com",
    "yahooo.com": "yahoo.com", "yahoo.con": "yahoo.com", "yhoo.com": "yahoo.com", "iclod.com": "icloud.com",
    "icloud.con": "icloud.com",
}

DISPOSABLE = {
    line.strip().lower()
    for line in (Path(__file__).parent / "data" / "disposable_domains.txt").read_text().splitlines()
    if line.strip() and not line.startswith("#")
}

_ANGLE = re.compile(r"<([^<>]+)>\s*$")
_INVISIBLE = re.compile("[\u200b-\u200f\u2060\ufeff\u00ad]")


def clean(raw: str) -> str:
    """'Asha Rao <Asha@Acme.com> ' -> 'asha@acme.com'. Returns '' for a blank cell."""
    s = _INVISIBLE.sub("", raw or "").replace("\u00a0", " ").strip()
    if m := _ANGLE.search(s):
        s = m.group(1)
    if s.lower().startswith("mailto:"):
        s = s[7:].split("?")[0]
    return s.strip(" \t\r\n'\",;").lower()


def parse(raw: str) -> tuple[str, str | None]:
    """Returns (address, None) if well formed, or (cleaned text, reason) if not."""
    s = clean(raw)
    if not s:
        return "", "blank"
    try:
        v = validate_email(s, check_deliverability=False)
    except EmailNotValidError:
        return s[:320], "bad_syntax"
    if not v.ascii_email:
        return s[:320], "unsupported_characters"
    return v.ascii_email.lower(), None


def split(email: str) -> tuple[str, str]:
    local, _, domain = email.rpartition("@")
    return local, domain


def is_role(local: str) -> bool:
    return local.split("+")[0] in ROLE


def is_disposable(domain: str) -> bool:
    parts = domain.split(".")
    return any(".".join(parts[i:]) in DISPOSABLE for i in range(len(parts) - 1))
