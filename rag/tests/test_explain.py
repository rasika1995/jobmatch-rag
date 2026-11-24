"""E6.2: matched skills must be real; evidence is verbatim from the posting."""
from app.explain import evidence_span, llm_rationale, matched_and_missing
from app.schemas import MatchFilters, MatchRequest
from app.server import match_jobs
from app.skills import get_dictionary
from tests.conftest import NOW, make_profile


def test_every_matched_skill_is_in_the_posting_text(built_index, fake, settings):
    st, _ = built_index
    res = match_jobs(MatchRequest(profile=make_profile(), filters=MatchFilters(as_of=NOW, seniority_band=None)),
                     store=st, client=fake, settings=settings, use_llm_summary=False)
    d = get_dictionary()
    for r in res.results:
        for s in r.matched_skills:
            assert d.grounded(s, r.job.description_original), f"{s} not in posting {r.job.job_uid}"
        assert r.evidence_span.rstrip("…") in r.job.description_original
        assert set(r.missing_must_haves) <= set(make_profile().must_have_skills)


def test_matched_and_missing_and_evidence(built_index):
    st, _ = built_index
    job = next(st.load_artefact(pl["job_uid"]) for pl in st.payloads if pl["company"] == "Beta Bank")
    matched, missing = matched_and_missing(make_profile(), job)
    assert "Python" in matched and "Apache Spark" in missing
    assert "Python" in evidence_span(job, matched)


def test_rationale_with_unfacted_skill_is_dropped(built_index, fake, settings):
    st, _ = built_index
    job = st.load_artefact(st.payloads[0]["job_uid"])
    fake._explain = lambda u: {"rationale": "Great fit thanks to COBOL and Python."}
    assert llm_rationale(make_profile(), job, ["Python"], [], "Python", fake, settings) is None
    fake._explain = lambda u: {"rationale": "Strong overlap on Python."}
    assert llm_rationale(make_profile(), job, ["Python"], [], "Python", fake, settings) == "Strong overlap on Python."
