"""Core data types (brief Appendix C)."""
from __future__ import annotations

import hashlib
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

SourceName = Literal["linkedin_dataset", "jsearch", "serpapi", "manual", "adzuna", "other"]
WorkMode = Literal["remote", "hybrid", "onsite", "unknown"]
Seniority = Literal["intern", "junior", "mid", "senior", "lead", "principal", "manager", "director", "unknown"]
Status = Literal["open", "closed", "stale", "unknown"]

SENIORITY_ORDER = ["intern", "junior", "mid", "senior", "lead", "principal", "manager", "director"]


class Location(BaseModel):
    city: str | None = None
    region: str | None = None
    country_code: str | None = None
    raw: str | None = None

    def label(self) -> str:
        parts = [p for p in (self.city, self.region, self.country_code) if p]
        return ", ".join(parts) or (self.raw or "Unknown location")


class Salary(BaseModel):
    min: float | None = None
    max: float | None = None
    currency: str | None = None
    period: str | None = None


class Provenance(BaseModel):
    source: SourceName
    source_job_id: str = Field(min_length=1)
    url: str = Field(min_length=8)
    is_linkedin: bool = False
    fetched_at: datetime
    raw_ref: str = ""


class RawPosting(BaseModel):
    """What a connector returns: source fields, minimally parsed. Normalised later."""
    source: SourceName
    source_job_id: str | None = None
    url: str | None = None
    is_linkedin: bool = False
    fetched_at: datetime | None = None
    raw_ref: str = ""
    title: str = ""
    company: str = ""
    location_raw: str | None = None
    city: str | None = None
    region: str | None = None
    country: str | None = None
    description: str = ""
    posted_at_raw: str | float | int | None = None
    expires_at_raw: str | float | int | None = None
    is_remote: bool | None = None
    work_mode_raw: str | None = None
    seniority_raw: str | None = None
    employment_type_raw: str | None = None
    salary_min: float | None = None
    salary_max: float | None = None
    salary_currency: str | None = None
    salary_period: str | None = None
    skills_seed: list[str] = Field(default_factory=list)
    closed: bool | None = None
    job_family: str | None = None


class JobPosting(BaseModel):
    job_uid: str
    title_original: str
    title_canonical: str
    company: str
    location: Location
    work_mode: WorkMode = "unknown"
    employment_type: str | None = None
    seniority: Seniority = "unknown"
    job_family: str | None = None
    salary: Salary | None = None
    description_original: str
    skills: list[str] = Field(default_factory=list)
    skills_nice: list[str] = Field(default_factory=list)
    years_experience: int | None = None
    responsibilities_summary: str = ""
    search_text: str = ""
    posted_at: datetime | None = None
    expires_at: datetime | None = None
    last_verified_at: datetime
    status: Status = "unknown"
    sources: list[Provenance] = Field(min_length=1)

    @property
    def primary(self) -> Provenance:
        return self.sources[0]

    @property
    def is_linkedin(self) -> bool:
        return any(s.is_linkedin for s in self.sources)

    @staticmethod
    def make_uid(source: str, source_job_id: str) -> str:
        return hashlib.sha1(f"{source}:{source_job_id}".encode()).hexdigest()[:20]


class JDProfile(BaseModel):
    title: str
    title_canonical: str = ""
    job_family: str | None = None
    seniority: Seniority = "unknown"
    must_have_skills: list[str] = Field(default_factory=list)
    nice_to_have_skills: list[str] = Field(default_factory=list)
    years_experience: int | None = None
    location: Location | None = None
    work_mode: WorkMode = "unknown"
    employment_type: str | None = None
    salary: Salary | None = None
    summary: str = ""


class MatchFilters(BaseModel):
    countries: list[str] | None = None
    work_modes: list[WorkMode] | None = None
    seniority_band: int | None = 1          # +/- levels around the profile seniority; None = off
    posted_within_days: int | None = None   # default = settings.freshness_days
    linkedin_only: bool = False
    as_of: datetime | None = None           # reference "now" (evaluation on snapshot data)


class MatchResult(BaseModel):
    job: JobPosting
    rank: int
    score: float
    score_breakdown: dict[str, float]
    label: Literal["strong", "good", "weak"]
    matched_skills: list[str]
    missing_must_haves: list[str]
    evidence_span: str
    rationale: str | None = None


class GroundedSummary(BaseModel):
    text: str
    citations: list[int] = Field(default_factory=list)
    claims: list[dict] = Field(default_factory=list)
    mode: Literal["generated", "template"]
    validated: bool
    model: str | None = None
    facts_pack_hash: str = ""


class Abstain(BaseModel):
    reason: str
    suggestions: list[str] = Field(default_factory=list)


class MatchRequest(BaseModel):
    profile: JDProfile
    filters: MatchFilters = Field(default_factory=MatchFilters)
    k: int = 20
    use_llm_rerank: bool = False
    explain_with_llm: bool = False


class MatchResponse(BaseModel):
    profile: JDProfile
    results: list[MatchResult]
    summary: GroundedSummary | None = None
    linkedin_search_links: list[dict]
    abstain: Abstain | None = None
    notices: list[str] = Field(default_factory=list)
    timings_ms: dict[str, float]
    index: dict


class ParseResponse(BaseModel):
    profile: JDProfile
    source_text_chars: int
    ocr_used: bool
    warnings: list[str] = Field(default_factory=list)
