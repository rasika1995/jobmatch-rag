"""Deterministic normalisation: title, seniority, location, work mode, dates, salary.
Also the first provenance gate: a RawPosting that cannot name source/id/url/fetched_at is rejected."""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path

from .config import get_settings
from .schemas import JobPosting, Location, Provenance, RawPosting, Salary


class RejectError(ValueError):
    pass


# ---------------------------------------------------------------- resources
@lru_cache
def _resources(resources_dir: str) -> dict:
    d = Path(resources_dir)
    return {
        "titles": json.loads((d / "title_synonyms.json").read_text()),
        "seniority": json.loads((d / "seniority_rules.json").read_text()),
    }


def res() -> dict:
    return _resources(str(get_settings().resources_dir))


# ---------------------------------------------------------------- dates
def parse_dt(value, ref: datetime | None = None) -> datetime | None:
    """epoch s / ms, ISO strings, 'YYYY-MM-DD', and '3 days ago' (relative to ref)."""
    if value is None or value == "" or (isinstance(value, float) and value != value):
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if isinstance(value, (int, float)) or (isinstance(value, str) and re.fullmatch(r"\d{9,14}(\.\d+)?", value.strip())):
        v = float(value)
        if v > 1e11:        # milliseconds
            v /= 1000.0
        if not (946684800 <= v <= 4102444800):   # 2000..2100 sanity window
            return None
        return datetime.fromtimestamp(v, tz=timezone.utc)
    s = str(value).strip()
    m = re.search(r"(\d+)\+?\s*(minute|hour|day|week|month)s?\s+ago", s.lower())
    if m:
        ref = ref or datetime.now(timezone.utc)
        n, unit = int(m.group(1)), m.group(2)
        return ref - {"minute": timedelta(minutes=n), "hour": timedelta(hours=n), "day": timedelta(days=n),
                      "week": timedelta(weeks=n), "month": timedelta(days=30 * n)}[unit]
    if s.lower() in ("today", "just now", "just posted"):
        return ref or datetime.now(timezone.utc)
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


# ---------------------------------------------------------------- titles & seniority
NOISE = re.compile(r"(!+|\burgent(ly)?\b|\bhiring\b|\bimmediate(ly)?\b|\bnew\b(?= role)|\*+)", re.I)
MODE_WORDS = re.compile(r"\b(remote|hybrid|on-?site|in[- ]office|wfh|work from home|full[- ]time|part[- ]time|contract|permanent)\b", re.I)
LEVEL_WORDS = re.compile(r"\b(senior|sr\.?|junior|jr\.?|lead|staff|principal|mid[- ]level|mid|entry[- ]level|"
                         r"graduate|intern(ship)?|trainee|head of|associate|i{1,3}|iv|v|[1-5])\b", re.I)


def canonical_title(title: str) -> str:
    t = NOISE.sub(" ", title or "")
    t = re.sub(r"\(.*?\)|\[.*?\]", " ", t)               # (Hybrid) [London]
    t = re.split(r"\s[-|–—@]\s|\s/\s(?=[A-Z][a-z]+,)", t)[0]   # "Data Engineer - London"
    t = t.split(",")[0]
    t = MODE_WORDS.sub(" ", t)
    t = LEVEL_WORDS.sub(" ", t)
    t = re.sub(r"[^a-z0-9+#./ ]", " ", t.lower())
    t = re.sub(r"\s+", " ", t).strip(" ./")
    for canon, syns in res()["titles"].items():
        if t == canon or t in syns:
            return canon
    return t


def seniority_of(title: str, raw: str | None = None, years: int | None = None) -> str:
    rules = res()["seniority"]
    tl = f" {(title or '').lower()} "
    # title cues first (most specific levels first)
    for level in ["director", "principal", "lead", "manager", "senior", "intern", "junior", "mid"]:
        for kw in rules[level]:
            if re.search(rf"(?<![a-z]){re.escape(kw)}(?![a-z])", tl):
                if level == "manager" and re.search(r"\b(product|project|program|account|marketing|sales|office)\s+manager", tl):
                    continue  # functional titles, not people-management seniority
                return level
    if re.search(r"\b(ii|2)\b", tl):
        return "mid"
    if re.search(r"\b(iii|3)\b", tl):
        return "senior"
    if raw:
        lvl = rules.get("dataset_levels", {}).get(raw.strip())
        if lvl:
            return lvl
        r = raw.lower()
        for level in ["director", "senior", "junior", "intern", "mid", "lead"]:
            if level in r:
                return level
    if years is not None:
        return "junior" if years < 2 else "mid" if years < 5 else "senior" if years < 8 else "lead"
    return "unknown"


# ---------------------------------------------------------------- location
US_STATES = {"AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "FL", "GA", "HI", "ID", "IL", "IN", "IA", "KS", "KY",
             "LA", "ME", "MD", "MA", "MI", "MN", "MS", "MO", "MT", "NE", "NV", "NH", "NJ", "NM", "NY", "NC", "ND",
             "OH", "OK", "OR", "PA", "RI", "SC", "SD", "TN", "TX", "UT", "VT", "VA", "WA", "WV", "WI", "WY", "DC"}
COUNTRY_ALIASES = {"uk": "GB", "united kingdom": "GB", "england": "GB", "scotland": "GB", "wales": "GB",
                   "great britain": "GB", "usa": "US", "us": "US", "united states": "US", "united states of america": "US",
                   "uae": "AE", "south korea": "KR", "russia": "RU", "vietnam": "VN", "the netherlands": "NL"}


@lru_cache(maxsize=4096)
def country_code(name: str | None) -> str | None:
    if not name:
        return None
    n = name.strip().lower().strip(".")
    if n in COUNTRY_ALIASES:
        return COUNTRY_ALIASES[n]
    if len(n) == 2 and n.upper() not in US_STATES:
        import pycountry
        c = pycountry.countries.get(alpha_2=n.upper())
        return c.alpha_2 if c else None
    if len(n) == 3:
        import pycountry
        c = pycountry.countries.get(alpha_3=n.upper())
        if c:
            return c.alpha_2
    try:
        import pycountry
        return pycountry.countries.lookup(n).alpha_2
    except LookupError:
        return None


@lru_cache(maxsize=1)
def _city_index() -> dict[str, str]:
    import geonamescache
    best: dict[str, tuple[int, str]] = {}
    for c in geonamescache.GeonamesCache().get_cities().values():
        k = c["name"].lower()
        if k not in best or c["population"] > best[k][0]:
            best[k] = (c["population"], c["countrycode"])
    return {k: v[1] for k, v in best.items()}


def parse_location(raw: str | None = None, city: str | None = None, region: str | None = None,
                   country: str | None = None) -> Location:
    if city or country:
        cc = country_code(country) if country else None
        if not cc and region and region.upper() in US_STATES:
            cc = "US"
        if not cc and city:
            cc = _city_index().get(city.lower())
        return Location(city=city, region=region, country_code=cc, raw=raw or ", ".join(p for p in (city, region, country) if p))
    if not raw:
        return Location()
    text = re.sub(r"\((remote|hybrid|on-?site)\)", "", raw, flags=re.I).strip()
    if re.fullmatch(r"(?i)(remote|anywhere|worldwide)", text):
        return Location(raw=raw)
    parts = [p.strip() for p in text.split(",") if p.strip()]
    loc = Location(raw=raw)
    if not parts:
        return loc
    if len(parts) == 1:
        cc = country_code(parts[0])
        if cc:
            loc.country_code = cc
        else:
            parts[0] = re.sub(r"(?i)^greater\s+", "", parts[0])
            parts[0] = re.sub(r"(?i)\s+(metropolitan\s+|metro\s+|bay\s+)?area$", "", parts[0]).strip()
            loc.city = parts[0]
            loc.country_code = _city_index().get(parts[0].lower())
        return loc
    last = parts[-1]
    if last.upper() in US_STATES:
        loc.city, loc.region, loc.country_code = parts[0], last.upper(), "US"
        return loc
    cc = country_code(last)
    loc.country_code = cc
    loc.city = parts[0] if parts[0].lower() not in COUNTRY_ALIASES else None
    if len(parts) >= 3:
        loc.region = parts[1]
    if not cc and loc.city:
        loc.country_code = _city_index().get(loc.city.lower())
    return loc


# ---------------------------------------------------------------- work mode, employment type, salary
def work_mode_of(title: str = "", location_raw: str | None = None, description: str = "",
                 is_remote: bool | None = None, raw: str | None = None) -> str:
    head = f"{title} {location_raw or ''} {raw or ''}".lower()
    if "hybrid" in head:
        return "hybrid"
    if re.search(r"\bremote\b|work from home|\bwfh\b", head) or is_remote is True:
        return "remote"
    if re.search(r"on-?site|in[- ]office", head):
        return "onsite"
    d = description.lower()
    if re.search(r"\bhybrid\b", d):
        return "hybrid"
    if re.search(r"fully remote|100% remote|remote[- ]first|remote position|this is a remote|work from anywhere", d):
        return "remote"
    if re.search(r"\bon-?site\b|in[- ]office|in the office \d|\d days? (a|per) week in (the|our) office", d):
        return "onsite"
    return "unknown"


def employment_type_of(raw: str | None) -> str | None:
    if not raw:
        return None
    r = raw.lower().replace("_", "-").replace(" ", "-")
    for k, v in [("full", "full-time"), ("part", "part-time"), ("contract", "contract"), ("contractor", "contract"),
                 ("intern", "internship"), ("temp", "temporary"), ("volunteer", "volunteer")]:
        if k in r:
            return v
    return raw.lower()


def salary_of(rp: RawPosting) -> Salary | None:
    if rp.salary_min is None and rp.salary_max is None:
        return None
    return Salary(min=rp.salary_min, max=rp.salary_max, currency=rp.salary_currency,
                  period=(rp.salary_period or "").lower() or None)


YEARS = re.compile(r"(\d{1,2})\s*\+?\s*(?:-\s*\d{1,2}\s*)?(?:years?|yrs?)", re.I)


def years_of(text: str) -> int | None:
    vals = [int(m.group(1)) for m in YEARS.finditer(text or "") if 0 < int(m.group(1)) <= 25]
    return min(vals) if vals else None


# ---------------------------------------------------------------- main entry
def check_provenance(rp: RawPosting) -> None:
    missing = [f for f in ("source", "source_job_id", "url", "fetched_at") if not getattr(rp, f)]
    if missing:
        raise RejectError(f"missing provenance: {', '.join(missing)}")
    if not str(rp.url).startswith(("http://", "https://")):
        raise RejectError(f"invalid url: {rp.url!r}")
    if not (rp.title or "").strip():
        raise RejectError("missing title")
    if len((rp.description or "").strip()) < 50:
        raise RejectError("description too short (<50 chars)")


def normalise(rp: RawPosting) -> JobPosting:
    check_provenance(rp)
    fetched = parse_dt(rp.fetched_at)
    posted = parse_dt(rp.posted_at_raw, ref=fetched)
    expires = parse_dt(rp.expires_at_raw, ref=fetched)
    years = years_of(rp.description)
    loc = parse_location(rp.location_raw, rp.city, rp.region, rp.country)
    prov = Provenance(source=rp.source, source_job_id=str(rp.source_job_id), url=str(rp.url),
                      is_linkedin=rp.is_linkedin, fetched_at=fetched, raw_ref=rp.raw_ref)
    return JobPosting(
        job_uid=JobPosting.make_uid(rp.source, str(rp.source_job_id)),
        title_original=rp.title.strip(),
        title_canonical=canonical_title(rp.title),
        company=(rp.company or "Unknown company").strip(),
        location=loc,
        work_mode=work_mode_of(rp.title, rp.location_raw, rp.description, rp.is_remote, rp.work_mode_raw),
        employment_type=employment_type_of(rp.employment_type_raw),
        seniority=seniority_of(rp.title, rp.seniority_raw, years),
        job_family=rp.job_family,
        salary=salary_of(rp),
        description_original=rp.description,
        years_experience=years,
        posted_at=posted,
        expires_at=expires,
        last_verified_at=fetched,
        status="closed" if rp.closed else "open",
        sources=[prov],
    )
