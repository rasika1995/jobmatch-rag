"""JSearch (RapidAPI / OpenWeb Ninja): licensed job-search API that indexes public listings,
including LinkedIn's (job_publisher == "LinkedIn" or a linkedin.com apply link)."""
from __future__ import annotations

from datetime import datetime, timezone

from ..config import Settings, get_settings
from ..schemas import RawPosting
from .base import Budget, UpstreamSourceError, guarded_get, is_linkedin_url, save_raw, timed_call

HOST = "jsearch.p.rapidapi.com"


def parse_jsearch(payload: dict, raw_ref: str = "", fetched_at: datetime | None = None) -> list[RawPosting]:
    fetched_at = fetched_at or datetime.now(timezone.utc)
    out: list[RawPosting] = []
    for j in payload.get("data") or []:
        links = [j.get("job_apply_link")] + [o.get("apply_link") for o in (j.get("apply_options") or [])]
        links = [l for l in links if l]
        li = next((l for l in links if is_linkedin_url(l)), None)
        url = li or (links[0] if links else None)
        publisher_li = (j.get("job_publisher") or "").strip().lower() == "linkedin"
        out.append(RawPosting(
            source="jsearch", source_job_id=j.get("job_id"), url=url,
            is_linkedin=bool(li) or (publisher_li and is_linkedin_url(url)),
            fetched_at=fetched_at, raw_ref=raw_ref,
            title=j.get("job_title") or "", company=j.get("employer_name") or "",
            city=j.get("job_city"), region=j.get("job_state"), country=j.get("job_country"),
            location_raw=j.get("job_location"),
            description=j.get("job_description") or "",
            posted_at_raw=j.get("job_posted_at_datetime_utc") or j.get("job_posted_at_timestamp"),
            expires_at_raw=j.get("job_offer_expiration_datetime_utc"),
            is_remote=j.get("job_is_remote"),
            employment_type_raw=j.get("job_employment_type"),
            salary_min=j.get("job_min_salary"), salary_max=j.get("job_max_salary"),
            salary_currency=j.get("job_salary_currency"), salary_period=j.get("job_salary_period"),
            skills_seed=j.get("job_required_skills") or [],
        ))
    return out


class JSearchSource:
    name = "jsearch"

    def __init__(self, settings: Settings | None = None):
        self.s = settings or get_settings()
        self.budget = Budget("jsearch", self.s)

    def available(self) -> tuple[bool, str]:
        if not self.s.jsearch_api_key:
            return False, "JSEARCH_API_KEY not set"
        rem = self.budget.remaining()
        if rem is not None and rem <= 0:
            return False, "monthly budget exhausted"
        return True, f"{rem} calls left this month"

    def search(self, query: str, location: str | None = None, page: int = 1,
               date_posted: str = "week") -> list[RawPosting]:
        ok, why = self.available()
        if not ok:
            raise UpstreamSourceError(self.name, why)
        q = f"{query} in {location}" if location and location.lower() != "remote" else query
        params = {"query": q, "page": page, "num_pages": 1, "date_posted": date_posted}
        if location and location.lower() == "remote":
            params["remote_jobs_only"] = "true"
        headers = {"X-RapidAPI-Key": self.s.jsearch_api_key, "X-RapidAPI-Host": HOST}

        def call():
            r = guarded_get(self.name, f"https://{HOST}/search", params=params, headers=headers)
            if r.status_code >= 400:
                raise UpstreamSourceError(self.name, f"HTTP {r.status_code}: {r.text[:200]}")
            return r.json()

        payload = timed_call(self.budget, q, call)
        ref = save_raw(self.s, self.name, f"{q}|{page}|{date_posted}", payload)
        return parse_jsearch(payload, raw_ref=ref)
