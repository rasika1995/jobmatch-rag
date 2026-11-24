from app.rank import cap_per_company, coverage, feature_rerank, label_for, llm_rerank, seniority_match
from app.schemas import MatchFilters, MatchRequest
from app.server import match_jobs
from tests.conftest import NOW, make_profile


def test_coverage_and_seniority_features():
    p = make_profile(must_have_skills=["Python", "SQL", "AWS", "Airflow"])
    assert coverage(p, ["python", "SQL"]) == 0.5
    assert seniority_match("senior", "senior") == 1.0
    assert seniority_match("senior", "lead") == 0.5
    assert seniority_match("junior", "director") == 0.0
    assert seniority_match("senior", "unknown") == 0.5


def test_labels():
    assert label_for(0.8, 0.45) == "strong" and label_for(0.5, 0.45) == "good" and label_for(0.3, 0.45) == "weak"
    assert label_for(0.8, 0.45, cov=0.4) == "good"      # high score but < 60% must-haves: not strong
    assert label_for(0.5, 0.45, cov=0.0) == "weak"      # top-ranked but no must-haves at all: weak


def test_score_breakdown_returned_for_every_result(built_index, fake, settings):
    st, _ = built_index
    res = match_jobs(MatchRequest(profile=make_profile(), filters=MatchFilters(as_of=NOW, seniority_band=None)),
                     store=st, client=fake, settings=settings, use_llm_summary=False)
    for r in res.results:
        assert {"dense", "bm25", "fused", "coverage", "seniority"} <= set(r.score_breakdown)
    assert res.results[0].job.company.startswith("Acme")


def test_company_cap():
    cands = [{"payload": {"company": "A"}} for _ in range(5)] + [{"payload": {"company": "B"}}]
    assert len(cap_per_company(cands, 3)) == 4


def test_llm_rerank_switch(built_index, fake, settings):
    st, _ = built_index
    req = MatchRequest(profile=make_profile(), filters=MatchFilters(as_of=NOW, seniority_band=None), use_llm_rerank=True)
    res = match_jobs(req, store=st, client=fake, settings=settings, use_llm_summary=False)
    assert "rerank" in fake.calls and "llm_rerank" in res.results[0].score_breakdown


def test_no_candidates_abstains_with_suggestions(built_index, fake, settings):
    st, _ = built_index
    req = MatchRequest(profile=make_profile(), filters=MatchFilters(as_of=NOW, countries=["JP"], work_modes=["onsite"]))
    res = match_jobs(req, store=st, client=fake, settings=settings)
    assert not res.results and res.abstain and res.summary is None
    assert any("location" in s for s in res.abstain.suggestions)
    assert res.linkedin_search_links


def test_all_weak_shows_top3_marked(built_index, fake, settings):
    st, _ = built_index
    nurse = make_profile(title="Registered Nurse", title_canonical="nurse", job_family="healthcare", seniority="mid",
                         must_have_skills=["Nursing", "Patient Care", "Electronic Health Records"], nice_to_have_skills=[],
                         location=None, work_mode="unknown", summary="Care for patients on a hospital ward.")
    res = match_jobs(MatchRequest(profile=nurse, filters=MatchFilters(as_of=NOW, seniority_band=None)),
                     store=st, client=fake, settings=settings, use_llm_summary=False)
    assert 0 < len(res.results) <= 3 and all(r.label == "weak" for r in res.results)
    assert any("weak" in n for n in res.notices)
