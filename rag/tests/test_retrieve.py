"""E5.1: hybrid retrieval with hard filters; zero filter violations."""
from app.retrieve import build_filter, retrieve, seniority_band
from app.schemas import Location, MatchFilters
from tests.conftest import NOW, make_profile


def run(st, fake, settings, profile=None, **f):
    return retrieve(profile or make_profile(), MatchFilters(as_of=NOW, **f), store=st, client=fake, settings=settings)


def test_hybrid_returns_scored_candidates_with_provenance(built_index, fake, settings):
    st, _ = built_index
    cands = run(st, fake, settings)
    assert cands and cands[0]["payload"]["title_canonical"] == "data engineer"
    for c in cands:
        pl = c["payload"]
        assert pl["primary_url"].startswith("https://") and pl["primary_source"] and pl["fetched_at"]
        assert {"dense", "bm25", "fused"} <= set(c)


def test_filters_have_zero_violations(built_index, fake, settings):
    st, _ = built_index
    cands = run(st, fake, settings, countries=["GB"], work_modes=["hybrid", "onsite"], seniority_band=1)
    assert cands
    band = seniority_band("senior", 1)
    for c in cands:
        pl = c["payload"]
        assert pl["status"] == "open"
        assert pl["country_code"] == "GB"
        assert pl["work_mode"] in ("hybrid", "onsite")
        assert pl["seniority"] in band + ["unknown"]


def test_linkedin_only_and_remote_filter(built_index, fake, settings):
    st, _ = built_index
    assert all(c["payload"]["is_linkedin"] for c in run(st, fake, settings, linkedin_only=True, seniority_band=None))
    fe = make_profile(title="Frontend Engineer", title_canonical="frontend engineer", seniority="mid",
                      must_have_skills=["React", "TypeScript"], location=None, work_mode="remote", job_family="software")
    rem = run(st, fake, settings, profile=fe, work_modes=["remote"], seniority_band=None)
    assert rem and all(c["payload"]["work_mode"] == "remote" for c in rem)
    assert rem[0]["payload"]["company"] in ("Delta Apps", "Gamma Web")


def test_posted_within_window(built_index, fake, settings):
    st, _ = built_index
    cands = run(st, fake, settings, posted_within_days=3, seniority_band=None)
    assert cands and all(c["payload"]["posted_at"] >= build_filter(make_profile(), MatchFilters(as_of=NOW, posted_within_days=3), settings)["posted_after"]
                         for c in cands)


def test_bm25_only_and_dense_only_modes(built_index, fake, settings):
    st, _ = built_index
    for mode in ("bm25", "dense"):
        c = retrieve(make_profile(), MatchFilters(as_of=NOW), store=st, client=fake, settings=settings, mode=mode)
        assert c and c[0]["payload"]["title_canonical"] == "data engineer"


def test_unknown_country_remote_jobs_pass_country_filter(built_index, fake, settings):
    st, _ = built_index
    p = make_profile(location=Location(country_code="GB"))
    cands = run(st, fake, settings, profile=p, countries=["GB"], seniority_band=None)
    assert any(c["payload"]["company"] == "Zeta Cloud" for c in cands)   # remote, no country
