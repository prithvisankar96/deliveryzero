"""All settings come from environment variables (see .env.example)."""
import os
from dataclasses import dataclass, field


def _int(name: str, default: int) -> int:
    return int(os.environ.get(name) or default)


def _list(name: str) -> list[str]:
    return [x.strip().lower() for x in (os.environ.get(name) or "").split(",") if x.strip()]


@dataclass
class Settings:
    api_key: str = field(default_factory=lambda: os.environ.get("API_KEY", ""))
    db_path: str = field(default_factory=lambda: os.environ.get("DB_PATH", "data/verifier.db"))

    reacher_url: str = field(default_factory=lambda: os.environ.get("REACHER_URL", "http://reacher:8080"))
    reacher_secret: str = field(default_factory=lambda: os.environ.get("REACHER_SECRET", ""))
    reacher_timeout: int = field(default_factory=lambda: _int("REACHER_TIMEOUT", 150))

    # Mailbox checks (each one is a real connection to someone's mail server).
    max_per_minute: int = field(default_factory=lambda: _int("MAX_PER_MINUTE", 20))
    max_per_day: int = field(default_factory=lambda: _int("MAX_PER_DAY", 2000))
    concurrency: int = field(default_factory=lambda: _int("CONCURRENCY", 6))
    small_host_gap: float = 5.0   # seconds between checks to the same small mail host
    big_host_gap: float = 1.0     # ... and to a large provider
    big_host_concurrency: int = 3
    retry_delays: tuple[int, ...] = (15 * 60, 60 * 60, 4 * 3600)

    # Your own addresses, known to exist. Used to notice when our IP is blocked.
    canaries: list[str] = field(default_factory=lambda: _list("CANARY_EMAILS"))
    canary_every: int = field(default_factory=lambda: _int("CANARY_EVERY", 200))
    canary_max_age: int = 2 * 3600

    # How long results stay valid, in days.
    ttl_safe: int = field(default_factory=lambda: _int("TTL_SAFE_DAYS", 30))
    ttl_invalid: int = field(default_factory=lambda: _int("TTL_INVALID_DAYS", 90))
    ttl_risky: int = field(default_factory=lambda: _int("TTL_RISKY_DAYS", 30))
    ttl_unknown: int = field(default_factory=lambda: _int("TTL_UNKNOWN_DAYS", 1))
    ttl_catch_all: int = field(default_factory=lambda: _int("TTL_CATCH_ALL_DAYS", 30))
    ttl_mx: int = 7
    delivered_window: int = field(default_factory=lambda: _int("DELIVERED_WINDOW_DAYS", 180))

    # When your own sending history is allowed to settle a catch-all domain.
    history_min: int = field(default_factory=lambda: _int("HISTORY_MIN_ADDRESSES", 5))
    history_good_pct: int = field(default_factory=lambda: _int("HISTORY_GOOD_BOUNCE_PCT", 2))
    history_bad_pct: int = field(default_factory=lambda: _int("HISTORY_BAD_BOUNCE_PCT", 10))

    job_retention_days: int = field(default_factory=lambda: _int("JOB_RETENTION_DAYS", 30))
    max_rows: int = field(default_factory=lambda: _int("MAX_ROWS", 50_000))
    max_upload_mb: int = field(default_factory=lambda: _int("MAX_UPLOAD_MB", 20))
