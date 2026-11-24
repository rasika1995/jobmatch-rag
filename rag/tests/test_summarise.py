"""E6.4: grounded summary is validated; planted false facts are caught; template fallback; never on abstain."""
import pytest

from app.schemas import MatchFilters, MatchRequest
from app.server import match_jobs
from app.summarise import build_facts, template_summary, validate_summary
from tests.conftest import NOW, make_profile


def _match(st, fake, settings, **filters):
    req = MatchRequest(profile=make_profile(), filters=MatchFilters(as_of=NOW, seniority_band=None, **filters))
    return match_jobs(req, store=st, client=fake, settings=settings, use_llm_summary=True)


def test_good_summary_is_generated_and_validated(built_index, fake, settings):
    st, _ = built_index
    res = _match(st, fake, settings)
    assert res.summary.mode == "generated" and res.summary.validated
    assert res.summary.citations == [1]
    assert all(1 <= c <= len(res.results) for c in res.summary.citations)


@pytest.mark.parametrize("mode", ["plant_company", "plant_skill", "plant_number", "plant_citation"])
def test_planted_false_facts_fall_back_to_template(built_index, fake, settings, mode):
    st, _ = built_index
    fake.summary_mode = mode
    res = _match(st, fake, settings)
    assert res.summary.mode == "template", f"validator missed {mode}"
    assert fake.calls.count("summary") == 2, "one retry before falling back"
    assert res.summary.claims and res.summary.claims[0]["validation_errors"]


def test_validator_catch_rate_direct(built_index, fake, settings):
    st, _ = built_index
    res = _match(st, fake, settings)
    facts = build_facts(make_profile(), res.results, 10)
    first = facts["results"][0]
    good = f"There are {facts['aggregates']['total_results']} matches. The strongest fit is {first['title']} at {first['company']} [1]."
    assert validate_summary(good, facts) == []
    planted = [good + " Also consider Microsoft [1].", good + " Most require Haskell [1].",
               good + " 93 are remote.", good + " See [42].", good + " Ask for Kubernetes per [1]."
               if "Kubernetes" not in first["skills"] else good + " See [42]."]
    caught = sum(1 for t in planted if validate_summary(t, facts))
    assert caught == len(planted)


def test_summary_model_outage_falls_back(built_index, fake, settings):
    st, _ = built_index
    fake.fail_purpose = {"summary"}
    res = _match(st, fake, settings)
    assert res.results and res.summary.mode == "template"


def test_no_summary_on_abstain(built_index, fake, settings):
    st, _ = built_index
    res = _match(st, fake, settings, countries=["JP"], work_modes=["onsite"])
    assert res.abstain and res.summary is None and "summary" not in fake.calls


def test_template_counts_come_from_code(built_index, fake, settings):
    st, _ = built_index
    res = _match(st, fake, settings)
    facts = build_facts(make_profile(), res.results, 10)
    t = template_summary(facts)
    assert t.startswith(f"{len(res.results)} matches")
    assert validate_summary(t, facts) == []
