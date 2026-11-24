"""Freshness rules: closed / stale / open, and the reference 'now' used everywhere."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from .schemas import JobPosting

DELETE_AFTER_DAYS = 90


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def compute_status(p: JobPosting, freshness_days: int, now: datetime | None = None) -> str:
    now = now or now_utc()
    if p.primary.source == "linkedin_dataset":
        now = p.primary.fetched_at   # snapshot data: "open" means open in the snapshot
    if p.status == "closed":
        return "closed"
    if p.expires_at and p.expires_at < now:
        return "closed"
    ref = p.posted_at or p.primary.fetched_at
    if ref and ref < now - timedelta(days=freshness_days * 2):
        return "stale"
    return "open"


def should_delete(p: JobPosting, now: datetime | None = None) -> bool:
    now = now or now_utc()
    ref = p.posted_at or p.primary.fetched_at
    return bool(ref and ref < now - timedelta(days=DELETE_AFTER_DAYS))


def apply_status(postings: list[JobPosting], freshness_days: int, now: datetime | None = None) -> dict:
    counts = {"open": 0, "closed": 0, "stale": 0, "unknown": 0}
    for p in postings:
        p.status = compute_status(p, freshness_days, now)  # type: ignore[assignment]
        counts[p.status] += 1
    return counts


def age_label(dt: datetime | None, now: datetime | None = None) -> str:
    if not dt:
        return "unknown"
    now = now or now_utc()
    secs = (now - dt).total_seconds()
    if secs < 3600:
        return "just now"
    if secs < 86400:
        return f"{int(secs // 3600)} h ago"
    return f"{int(secs // 86400)} d ago"
