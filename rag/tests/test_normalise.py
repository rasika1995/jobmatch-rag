"""E1.2: >= 15 tricky normalisation cases."""
from datetime import datetime, timezone

import pytest

from app.normalise import (RejectError, canonical_title, employment_type_of, normalise, parse_dt, parse_location,
                           seniority_of, work_mode_of, years_of)
from app.schemas import RawPosting

REF = datetime(2026, 11, 20, tzinfo=timezone.utc)


@pytest.mark.parametrize("value,expected_year", [
    (1713398400000, 2024),          # epoch ms
    (1713398400, 2024),             # epoch s
    ("1713398400000", 2024),        # epoch ms as string
    ("2026-11-18T09:00:00Z", 2026),  # ISO Z
    ("2026-11-18", 2026),
])
def test_parse_dt_formats(value, expected_year):
    assert parse_dt(value).year == expected_year


def test_relative_dates_and_garbage():
    assert parse_dt("3 days ago", ref=REF).day == 17
    assert parse_dt("2 weeks ago", ref=REF).day == 6
    assert parse_dt("30+ days ago", ref=REF).month == 10
    assert parse_dt(None) is None and parse_dt(float("nan")) is None and parse_dt("not a date") is None
    assert parse_dt(99999999999999) is None   # out-of-range epoch rejected, not 50,000 AD


@pytest.mark.parametrize("title,expected", [
    ("Senior Data Engineer", "data engineer"),
    ("Sr. Data Engineer - London (Hybrid)", "data engineer"),
    ("URGENT!!! Software Developer", "software engineer"),
    ("Front-End Developer II", "frontend engineer"),
    ("Product Owner", "product manager"),
])
def test_canonical_title(title, expected):
    assert canonical_title(title) == expected


@pytest.mark.parametrize("title,raw,years,expected", [
    ("Sr. Backend Engineer", None, None, "senior"),
    ("Staff Engineer", None, None, "lead"),
    ("Software Engineer II", None, None, "mid"),
    ("Data Analyst", "Entry level", None, "junior"),
    ("Product Manager", None, None, "unknown"),         # functional title, not people-management
    ("Engineering Manager", None, None, "manager"),
    ("Data Engineer", None, 6, "senior"),
    ("VP of Engineering", None, None, "director"),
])
def test_seniority(title, raw, years, expected):
    assert seniority_of(title, raw, years) == expected


@pytest.mark.parametrize("raw,city,cc", [
    ("London, England, United Kingdom", "London", "GB"),
    ("New York, NY", "New York", "US"),
    ("United States", None, "US"),
    ("Greater London Area", "London", "GB"),
    ("Berlin", "Berlin", "DE"),
    ("Remote", None, None),
])
def test_parse_location(raw, city, cc):
    loc = parse_location(raw)
    assert loc.city == city and loc.country_code == cc


def test_work_mode_rules():
    assert work_mode_of("Data Engineer", "Remote - US") == "remote"
    assert work_mode_of("Data Engineer (Hybrid)", "London") == "hybrid"
    assert work_mode_of("Engineer", "London", "We are a remote-first company.") == "remote"
    assert work_mode_of("Engineer", "London", "You will work with remote teams.") == "unknown"
    assert work_mode_of("Engineer", "London", "", is_remote=True) == "remote"


def test_employment_type_and_years():
    assert employment_type_of("FULLTIME") == "full-time"
    assert employment_type_of("Contract") == "contract"
    assert years_of("We need 5+ years of Python and 3 years of AWS") == 3
    assert years_of("no numbers here") is None


def test_normalise_rejects_missing_provenance():
    rp = RawPosting(source="jsearch", source_job_id="x", url=None, fetched_at=REF, title="Data Engineer",
                    description="A long enough description of a data engineering role with Python.")
    with pytest.raises(RejectError, match="url"):
        normalise(rp)


def test_normalise_full_posting(raw_postings):
    p = normalise(raw_postings[0])
    assert p.title_canonical == "data engineer" and p.seniority == "senior"
    assert p.location.country_code == "GB" and p.work_mode == "hybrid"
    assert p.primary.is_linkedin and p.sources[0].fetched_at == REF
