"""SerpApi Google Jobs (engine=google_jobs). LinkedIn appears as `via` and in apply_options."""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

from ..config import Settings, get_settings
from ..schemas import RawPosting
from .base import Budget, UpstreamSourceError, guarded_get, is_linkedin_url, save_raw, timed_call


def relative_to_iso(text: str | None, fetched_at: datetime) -> str | None:
    """'3 days ago' -> ISO timestamp relative to fetched_at."""
    if not text:
        return None
    m = re.search(r"(\d+)\+?\s*(minute|hour|day|week|month)s?\s+ago", text.lower())
    if not m:
        return None
    n, unit = int(m.group(1)), m.group(2)
    delta = {"minute": timedelta(minutes=n), "hour": timedelta(hours=n), "day": timedelta(days=n),
             "week": timedelta(weeks=n), "month": timedelta(days=30 * n)}[unit]
    return (fetched_at - delta).isoformat()


def parse_serpapi(payload: dict, raw_ref: str = "", fetched_at: datetime | None = None) -> list[RawPosting]:
    fetched_at = fetched_at or datetime.now(timezone.utc)
    out: list[RawPosting] = []
    for j in payload.get("jobs_results") or []:
        links = [o.get("link") for o in (j.get("apply_options") or []) if o.get("link")]
        if j.get("share_link"):
            links.append(j["share_link"])
        li = next((l for l in links if is_linkedin_url(l)), None)
        url = li or (links[0] if links else None)
        ext = j.get("detected_extensions") or {}
        out.append(RawPosting(
            source="serpapi", source_job_id=j.get("job_id"), url=url, is_linkedin=bool(li),
            fetched_at=fetched_at, raw_ref=raw_ref,
            title=j.get("title") or "", company=j.get("company_name") or "",
            location_raw=j.get("location"), description=j.get("description") or "",
            posted_at_raw=relative_to_iso(ext.get("posted_at"), fetched_at),
            is_remote=ext.get("work_from_home"), employment_type_raw=ext.get("schedule_type"),
        ))
    return out


class SerpApiJobsSource:
    name = "serpapi"

    def __init__(self, settings: Settings | None = None):
        self.s = settings or get_settings()
        self.budget = Budget("serpapi", self.s)

    def available(self) -> tuple[bool, str]:
        if not self.s.serpapi_api_key:
            return False, "SERPAPI_API_KEY not set"
        rem = self.budget.remaining()
        if rem is not None and rem <= 0:
            return False, "monthly budget exhausted"
        return True, f"{rem} calls left this month"

    def search(self, query: str, location: str | None = None, page: int = 1,
               date_posted: str = "week") -> list[RawPosting]:
        ok, why = self.available()
        if not ok:
            raise UpstreamSourceError(self.name, why)
        params = {"engine": "google_jobs", "q": query, "api_key": self.s.serpapi_api_key, "hl": "en"}
        if location and location.lower() != "remote":
            params["location"] = location
        elif location:
            params["q"] = f"{query} remote"
        chips = {"today": "date_posted:today", "3days": "date_posted:3days", "week": "date_posted:week",
                 "month": "date_posted:month"}
        if date_posted in chips:
            params["chips"] = chips[date_posted]

        def call():
            r = guarded_get(self.name, "https://serpapi.com/search.json", params=params)
            if r.status_code >= 400:
                raise UpstreamSourceError(self.name, f"HTTP {r.status_code}: {r.text[:200]}")
            return r.json()

        payload = timed_call(self.budget, query, call)
        ref = save_raw(self.s, self.name, f"{query}|{location}|{date_posted}", payload)
        return parse_serpapi(payload, raw_ref=ref)
