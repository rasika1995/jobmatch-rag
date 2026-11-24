"""Shared fixtures: isolated settings per test, a deterministic fake model client (no network),
and a small index built from tests/fixtures/postings.json."""
from __future__ import annotations

import hashlib
import json
import math
import re
from datetime import datetime, timezone
from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures"
RAG = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 11, 22, tzinfo=timezone.utc)


class FakeClient:
    """Bag-of-words hashing embedder + rule-based JSON responses. Counts calls like the real client."""

    def __init__(self, dims: int = 256):
        self.dims = dims
        self.calls_made = 0
        self.calls: list[str] = []
        self.summary_mode = "good"       # good | plant_company | plant_skill | plant_number | plant_citation
        self.fail_purpose: set[str] = set()

    def embed(self, texts, model=None):
        self.calls_made += 1
        self.calls.append("embed")
        out = []
        for t in texts:
            v = [0.0] * self.dims
            for tok in re.findall(r"[a-z0-9+#]+", t.lower()):
                h = int(hashlib.md5(tok.encode()).hexdigest(), 16)
                v[h % self.dims] += 1.0
            n = math.sqrt(sum(x * x for x in v)) or 1.0
            out.append([x / n for x in v])
        return out

    def chat_json(self, model, system, user, *, schema=None, max_tokens=1500, purpose="chat"):
        self.calls_made += 1
        self.calls.append(purpose)
        if purpose in self.fail_purpose:
            from app.openrouter import UpstreamModelError
            raise UpstreamModelError(model, "simulated outage")
        obj = getattr(self, f"_{purpose}", lambda u: {"ok": True})(user)
        return schema.model_validate(obj) if schema else obj

    def vision_text(self, image_bytes, prompt, model=None, mime="image/png"):
        self.calls_made += 1
        self.calls.append("ocr")
        return (FIXTURES / "jd_senior_data_engineer.txt").read_text()

    # --- canned behaviours
    def _extract_postings(self, user):
        ids = re.findall(r"### id: (\S+)", user)
        return {"items": [{"id": i, "must_have": ["Python", "Imaginary Skill Not In Text"], "nice_to_have": [],
                           "years_experience": None, "responsibilities_summary": ""} for i in ids]}

    def _extract_jd(self, user):
        from app.skills import get_dictionary
        skills = get_dictionary().find(user)
        first = next((l for l in user.splitlines() if l.strip()), "")
        if len(skills) < 2:
            return {"is_job_description": False, "reason_if_not": "no role or skills found"}
        title = re.split(r"\s[-|]\s|\(", first)[0].strip()
        loc = None
        m = re.search(r"-\s*([A-Z][A-Za-z ]+(?:,\s*[A-Z]{2})?)\s*(\(|$)", first)
        if m and "remote" not in m.group(1).lower():
            loc = m.group(1).strip()
        return {"is_job_description": True, "title": title, "must_have_skills": skills[:6],
                "nice_to_have_skills": skills[6:9], "location": loc, "work_mode": "unknown", "seniority": "unknown",
                "summary": "Builds things."}

    def _rerank(self, user):
        n = len(re.findall(r"^\[\d+\]", user, re.M))
        return {"items": [{"n": i, "score": max(0, 10 - i)} for i in range(1, n + 1)]}

    def _explain(self, user):
        return {"rationale": "Matches the target role on the listed skills."}

    def _summary(self, user):
        facts = json.loads(user.split("FACTS:\n", 1)[1].split("\n\nYour previous", 1)[0])
        agg, res = facts["aggregates"], facts["results"]
        first = res[0]
        text = f"There are {agg['total_results']} matches. The strongest fit is {first['title']} at {first['company']} [1]."
        if self.summary_mode == "plant_company":
            text += " Another great option is at Googlezon [1]."
        elif self.summary_mode == "plant_skill":
            text += " Most roles also ask for COBOL [1]."
        elif self.summary_mode == "plant_number":
            text += " 47 of them are remote."
        elif self.summary_mode == "plant_citation":
            text += " See also [99]."
        return {"text": text, "citations": [1], "claims": [{"sentence": text, "cited": [1]}]}

    def _readiness(self, user):
        return {"ok": True}


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    """Every test gets its own data dir, test key, memory backend and fresh singletons."""
    from app import config, openrouter, store
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("RESOURCES_DIR", str(RAG / "resources"))
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.setenv("VECTOR_BACKEND", "memory")
    monkeypatch.setenv("EMBED_MODEL", "fake-embed")
    monkeypatch.setenv("EMBED_DIMENSIONS", "0")
    monkeypatch.setenv("JOB_SOURCES", "manual")
    monkeypatch.setenv("JSEARCH_API_KEY", "")
    monkeypatch.setenv("SERPAPI_API_KEY", "")
    monkeypatch.setenv("ADMIN_TOKEN", "test-admin")
    config.get_settings.cache_clear()
    openrouter.set_client(None)
    store.set_store(None)
    yield
    config.get_settings.cache_clear()
    openrouter.set_client(None)
    store.set_store(None)


@pytest.fixture
def settings():
    from app.config import get_settings
    return get_settings()


@pytest.fixture
def fake():
    from app import openrouter
    c = FakeClient()
    openrouter.set_client(c)
    return c


@pytest.fixture
def raw_postings():
    from app.schemas import RawPosting
    return [RawPosting.model_validate(p) for p in json.loads((FIXTURES / "postings.json").read_text())]


@pytest.fixture
def built_index(settings, fake, raw_postings):
    """A memory index over the fixture postings (freshness evaluated at NOW)."""
    from app.pipeline import ingest
    from app.store import get_store
    st = get_store(settings)
    stats = ingest(raw_postings, store=st, client=fake, settings=settings, use_llm=False, now=NOW, log=lambda *_: None)
    return st, stats


def make_profile(**kw):
    from app.schemas import JDProfile, Location
    base = dict(title="Senior Data Engineer", title_canonical="data engineer", job_family="data", seniority="senior",
                must_have_skills=["Python", "SQL", "Apache Spark", "Airflow", "AWS"], nice_to_have_skills=["Databricks"],
                location=Location(city="London", country_code="GB"), work_mode="hybrid",
                summary="Build batch and streaming data pipelines.")
    base.update(kw)
    return JDProfile(**base)
