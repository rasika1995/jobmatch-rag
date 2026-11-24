"""Structure gate (story E0.4): every committed path in brief section 4.1 must exist."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]   # jobmatch-rag/

REQUIRED = """
.gitignore README.md REPORT.md docker-compose.yml
docs/JobMatch-RAG-Build-Brief.md docs/data-handling-note.md docs/reflection.md
rag/.env.example rag/requirements.txt rag/pytest.ini
rag/app/__init__.py rag/app/config.py rag/app/schemas.py rag/app/openrouter.py
rag/app/sources/__init__.py rag/app/sources/base.py rag/app/sources/dataset.py rag/app/sources/jsearch.py
rag/app/sources/serpapi_jobs.py rag/app/sources/manual.py
rag/app/normalise.py rag/app/skills.py rag/app/enrich.py rag/app/dedupe.py rag/app/store.py rag/app/freshness.py
rag/app/pipeline.py rag/app/jd_parse.py rag/app/pii.py rag/app/retrieve.py rag/app/rank.py rag/app/explain.py
rag/app/summarise.py rag/app/linkedin_links.py rag/app/diagnostics.py rag/app/server.py
rag/resources/skills_aliases.json rag/resources/soft_skill_stoplist.txt rag/resources/title_synonyms.json
rag/resources/seniority_rules.json rag/resources/seeds.yaml
rag/resources/example_jds/senior_data_engineer.txt rag/resources/example_jds/frontend_developer.txt
rag/resources/example_jds/product_manager.txt
rag/eval/__init__.py rag/eval/build_gold.py rag/eval/metrics.py rag/eval/run_eval.py
rag/scripts/check_models.py rag/scripts/build_index.py rag/scripts/refresh.py
rag/tests/__init__.py rag/tests/conftest.py
rag/tests/fixtures/postings.json rag/tests/fixtures/jsearch_response.json rag/tests/fixtures/serpapi_response.json
rag/tests/fixtures/jd_senior_data_engineer.txt rag/tests/fixtures/jd_junior_frontend.txt rag/tests/fixtures/jd_junk.txt
rag/tests/fixtures/jd_sample.pdf rag/tests/fixtures/jd_sample.docx rag/tests/fixtures/jd_screenshot.png
rag/tests/test_structure.py rag/tests/test_config.py rag/tests/test_normalise.py rag/tests/test_skills.py
rag/tests/test_dedupe.py rag/tests/test_store_provenance.py rag/tests/test_freshness.py
rag/tests/test_no_linkedin_fetch.py rag/tests/test_pii.py rag/tests/test_jd_parse.py rag/tests/test_retrieve.py
rag/tests/test_rank.py rag/tests/test_explain.py rag/tests/test_summarise.py rag/tests/test_linkedin_links.py
rag/tests/test_metrics.py rag/tests/test_server.py
rag/data/raw/linkedin_kaggle rag/data/raw/jsearch rag/data/raw/serpapi rag/data/cache/llm rag/data/cache/embeddings
rag/data/postings rag/data/gold rag/data/reports
web/.env.example web/package.json web/tsconfig.json web/app/layout.tsx web/app/page.tsx web/app/globals.css
web/components/StatusBadge.tsx web/components/JDInput.tsx web/components/ExampleJDs.tsx
web/components/ProfileChips.tsx web/components/FilterBar.tsx web/components/SummaryPanel.tsx
web/components/ResultsList.tsx web/components/JobCard.tsx web/components/SkillChips.tsx
web/components/SourcesExpander.tsx web/components/LinkedInSearchLinks.tsx web/components/EmptyState.tsx
web/components/ErrorBanner.tsx web/lib/api.ts web/lib/types.ts
""".split()


def test_required_paths_exist():
    missing = [p for p in REQUIRED if not (ROOT / p).exists()]
    assert not missing, f"Missing paths from brief section 4.1: {missing}"


def test_env_is_not_committed_template_has_no_key():
    tpl = (ROOT / "rag/.env.example").read_text()
    assert "OPENROUTER_API_KEY=\n" in tpl, ".env.example must ship with a blank key"
    gi = (ROOT / ".gitignore").read_text()
    assert ".env" in gi and "rag/data/**" in gi
