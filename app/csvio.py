"""Reading whatever CSV people upload, and writing it back with our columns added."""
import csv
import io

OUR_COLUMNS = ["ev_action", "ev_status", "ev_reason", "ev_suggestion", "ev_provider", "ev_duplicate", "ev_checked_at"]
EMAIL_NAMES = ("email", "email address", "e-mail", "work email", "business email", "mail", "contact email")


class BadCSV(ValueError):
    pass


def _text(data: bytes) -> str:
    if data[:4] == b"PK\x03\x04":
        raise BadCSV("This looks like an Excel file. Save it as CSV and upload that.")
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


def read(data: bytes, max_rows: int) -> tuple[list[str], list[list[str]]]:
    """Returns (column names, rows). A file with no header gets column_1, column_2..."""
    text = _text(data)
    if not text.strip():
        raise BadCSV("The file is empty.")
    first = next(line for line in text.splitlines() if line.strip())
    delimiter = max(",;\t|", key=first.count)
    if not first.count(delimiter):
        delimiter = ","
    try:
        rows = [r for r in csv.reader(io.StringIO(text, newline=""), delimiter=delimiter) if any(c.strip() for c in r)]
    except csv.Error as e:
        raise BadCSV(f"Couldn't read the file as CSV: {e}") from e
    width = max(map(len, rows))
    if any("@" in c for c in rows[0]):
        header = [f"column_{i + 1}" for i in range(width)]
    else:
        header, rows = [c.strip() for c in rows[0]], rows[1:]
        header += [f"column_{i + 1}" for i in range(len(header), width)]
    if not rows:
        raise BadCSV("The file has a header but no rows.")
    if len(rows) > max_rows:
        raise BadCSV(f"The file has {len(rows):,} rows; the limit is {max_rows:,}. Split it and upload the parts.")
    return header, [r + [""] * (width - len(r)) for r in rows]


def find_email_column(header: list[str], rows: list[list[str]], wanted: str | None = None) -> int:
    low = [h.lower().replace("_", " ").strip() for h in header]
    if wanted:
        w = wanted.lower().replace("_", " ").strip()
        if w in low:
            return low.index(w)
        raise BadCSV(f"There's no column called '{wanted}'. Columns: {', '.join(header)}")
    sample = rows[:200]
    score = [sum("@" in r[i] for r in sample) for i in range(len(header))]
    for name in EMAIL_NAMES:
        if name in low and score[low.index(name)]:
            return low.index(name)
    if not max(score):
        raise BadCSV("Couldn't find a column with email addresses.")
    return score.index(max(score))
