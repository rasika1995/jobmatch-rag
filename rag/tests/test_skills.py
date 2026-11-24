"""E2.1 / E2.2: canonical skills, ambiguity handling, grounding, cached and batched LLM extraction."""
from app.enrich import build_search_text, enrich_postings, split_skills
from app.normalise import normalise
from app.skills import get_dictionary


def test_aliases_canonicalise_both_sides():
    d = get_dictionary()
    assert d.find("We use k8s, Postgres and pyspark.") == ["Kubernetes", "PostgreSQL", "Apache Spark"]
    known, unknown = d.canonicalise(["postgres", "K8S", "Communication", "Quantum Basket Weaving"])
    assert known == ["PostgreSQL", "Kubernetes"]
    assert unknown == ["Quantum Basket Weaving"]   # soft skill dropped, unknown kept for review


def test_ambiguous_words_need_capitalisation():
    d = get_dictionary()
    assert "Go" not in d.find("you will go to meetings and excel at rust removal")
    assert "Excel" not in d.find("you will excel in this role")
    assert {"Go", "Excel"} <= set(d.find("Experience with Go and Excel"))
    assert "R" not in d.find("R&D lab")


def test_symbols_and_longest_match():
    d = get_dictionary()
    assert d.find("C++ and C# and .NET Core") == ["C++", "C#", ".NET"]
    assert d.find("React Native apps") == ["React Native"]


def test_split_must_vs_nice():
    text = "Requirements\n- Python and SQL\nNice to have\n- Databricks\n"
    must, nice = split_skills(text, ["Python", "SQL", "Databricks"])
    assert must == ["Python", "SQL"] and nice == ["Databricks"]


def test_search_text_shared_template():
    t = build_search_text("data engineer", "senior", ["Python"], ["Databricks"], "Builds pipelines", "data")
    assert t.startswith("senior data engineer | family: data | skills: Python | nice to have: Databricks")


def test_enrichment_keeps_original_and_drops_ungrounded(settings, fake, raw_postings):
    posts = [normalise(raw_postings[7])]        # accountant: dictionary finds >= 3 skills
    sparse = raw_postings[3].model_copy(update={"description": "Junior role building internal tools for our team. Apply today."})
    posts.append(normalise(sparse))               # < 3 skills -> needs LLM
    before = {p.job_uid: p.description_original for p in posts}
    stats = enrich_postings(posts, client=fake, use_llm=True, settings=settings)
    assert all(before[p.job_uid] == p.description_original for p in posts)
    assert stats["llm_needed"] == 1 and stats["llm_calls"] == 1
    assert "Imaginary Skill Not In Text" not in posts[1].skills   # LLM-invented skill dropped
    assert stats["dropped_ungrounded"] >= 1
    # a re-run is served entirely from cache: zero extraction calls
    fake.calls.clear()
    stats2 = enrich_postings([normalise(sparse)], client=fake, use_llm=True, settings=settings)
    assert stats2["llm_calls"] == 0 and stats2["llm_cached"] == 1 and "extract_postings" not in fake.calls
