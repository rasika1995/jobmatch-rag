"""Cross-source duplicate detection: the same job seen via several sources becomes one posting
that keeps every source URL (LinkedIn first)."""
from __future__ import annotations

import re
from datetime import timedelta

from rapidfuzz import fuzz

from .schemas import JobPosting

COMPANY_SUFFIX = re.compile(r"\b(inc|llc|ltd|limited|plc|gmbh|corp|corporation|co|company|group|holdings)\b\.?", re.I)


def norm_company(c: str) -> str:
    c = COMPANY_SUFFIX.sub("", (c or "").lower())
    return re.sub(r"[^a-z0-9]+", " ", c).strip()


def fingerprint(p: JobPosting) -> str:
    return f"{norm_company(p.company)}|{p.title_canonical}|{(p.location.city or '').lower()}"


def _same_job(a: JobPosting, b: JobPosting) -> bool:
    if norm_company(a.company) != norm_company(b.company):
        return False
    if (a.location.city or "").lower() != (b.location.city or "").lower():
        return False   # same company, different city = different job
    if a.title_canonical == b.title_canonical:
        return True
    if fuzz.token_set_ratio(a.title_original, b.title_original) < 90:
        return False
    if a.posted_at and b.posted_at and abs(a.posted_at - b.posted_at) > timedelta(days=7):
        return False
    return True


def merge(base: JobPosting, other: JobPosting) -> JobPosting:
    urls = {s.url for s in base.sources}
    for s in other.sources:
        if s.url not in urls:
            base.sources.append(s)
            urls.add(s.url)
    base.sources.sort(key=lambda s: (not s.is_linkedin,))
    if other.posted_at and (not base.posted_at or other.posted_at < base.posted_at):
        base.posted_at = other.posted_at
    if other.last_verified_at > base.last_verified_at:
        base.last_verified_at = other.last_verified_at
    if len(other.description_original) > len(base.description_original) * 1.5 and not base.skills:
        base.description_original = other.description_original
    return base


def dedupe(postings: list[JobPosting]) -> tuple[list[JobPosting], int]:
    """-> (unique postings, number merged). Same source_job_id from the same source is always a dup."""
    by_fp: dict[str, list[JobPosting]] = {}
    out: list[JobPosting] = []
    seen_uid: dict[str, JobPosting] = {}
    merged = 0
    for p in postings:
        if p.job_uid in seen_uid:                 # pagination repeat
            merge(seen_uid[p.job_uid], p)
            merged += 1
            continue
        key = f"{norm_company(p.company)}|{(p.location.city or '').lower()}"
        match = next((q for q in by_fp.get(key, []) if _same_job(q, p)), None)
        if match:
            merge(match, p)
            seen_uid[p.job_uid] = match
            merged += 1
            continue
        p.sources.sort(key=lambda s: (not s.is_linkedin,))
        by_fp.setdefault(key, []).append(p)
        seen_uid[p.job_uid] = p
        out.append(p)
    return out, merged
