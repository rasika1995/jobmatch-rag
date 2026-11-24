from datetime import datetime, timedelta, timezone

from app.freshness import compute_status
from app.normalise import normalise
from app.schemas import MatchFilters, MatchRequest
from app.server import match_jobs
from tests.conftest import NOW, make_profile


def test_expired_posting_is_closed(raw_postings):
    p = normalise(raw_postings[8])           # expires 2026-11-10
    assert compute_status(p, 30, NOW) == "closed"


def test_old_posting_is_stale(raw_postings):
    p = normalise(raw_postings[2])
    p.posted_at = NOW - timedelta(days=70)
    assert compute_status(p, 30, NOW) == "stale"


def test_snapshot_postings_judged_against_snapshot_date(raw_postings):
    rp = raw_postings[2].model_copy(update={"source": "linkedin_dataset", "fetched_at": datetime(2024, 4, 20, tzinfo=timezone.utc),
                                            "posted_at_raw": "2024-04-15T00:00:00Z"})
    assert compute_status(normalise(rp), 30, NOW) == "open"


def test_closed_job_never_appears_in_match(built_index, fake, settings):
    st, _ = built_index
    req = MatchRequest(profile=make_profile(), filters=MatchFilters(as_of=NOW, seniority_band=None), k=20)
    res = match_jobs(req, store=st, client=fake, settings=settings, use_llm_summary=False)
    assert res.results, "expected some open data-engineering matches"
    assert all(r.job.company != "Theta Corp" for r in res.results)
    assert all(r.job.status == "open" for r in res.results)
