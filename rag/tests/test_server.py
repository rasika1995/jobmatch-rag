"""E6.1: API contract, distinct error codes, artefact guard."""
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.openrouter import UpstreamModelError
from tests.conftest import NOW, make_profile

FX = Path(__file__).parent / "fixtures"


@pytest.fixture
def api(built_index):
    from app import store
    store.set_store(built_index[0])
    from app.server import app
    return TestClient(app)


def test_examples_and_health(api):
    ex = api.get("/examples").json()
    assert len(ex) == 3 and all(e["text"] for e in ex)
    h = api.get("/health").json()
    assert h["status"] in ("healthy", "degraded") and h["checks"]["index"]["points"] == 10


def test_parse_text_and_file(api, fake):
    r = api.post("/jd/parse", json={"text": (FX / "jd_senior_data_engineer.txt").read_text()})
    assert r.status_code == 200 and r.json()["profile"]["title"] == "Senior Data Engineer"
    with open(FX / "jd_sample.docx", "rb") as f:
        r = api.post("/jd/parse", files={"file": ("jd.docx", f, "application/octet-stream")})
    assert r.status_code == 200 and r.json()["source_text_chars"] > 200


def test_parse_junk_is_422(api, fake):
    r = api.post("/jd/parse", json={"text": "too short"})
    assert r.status_code == 422 and r.json()["error"] == "not_a_jd" and r.json()["code"] == "too_short"


def test_match_contract(api, fake):
    body = {"profile": make_profile().model_dump(), "filters": {"as_of": NOW.isoformat(), "seniority_band": None}, "k": 5}
    r = api.post("/match", json=body)
    assert r.status_code == 200
    j = r.json()
    assert {"results", "summary", "linkedin_search_links", "abstain", "timings_ms", "index", "profile"} <= set(j)
    assert set(j["timings_ms"]) >= {"retrieve", "rerank", "explain", "summarise"}
    first = j["results"][0]
    assert first["job"]["sources"][0]["url"].startswith("https://")


def test_job_endpoint_and_guard(api, built_index):
    uid = built_index[0].payloads[0]["job_uid"]
    assert api.get(f"/jobs/{uid}").status_code == 200
    assert api.get("/jobs/..%2F..%2Fsecrets").status_code in (400, 404)
    assert api.get("/jobs/doesnotexist").status_code == 404


def test_upstream_model_error_is_502(api, fake):
    def boom(*a, **k):
        raise UpstreamModelError("nvidia/x:free", "404 No endpoints found")
    fake.embed = boom
    body = {"profile": make_profile().model_dump(), "filters": {"as_of": NOW.isoformat()}}
    r = api.post("/match", json=body)
    assert r.status_code == 502 and r.json()["error"] == "upstream_model_error" and r.json()["model"] == "nvidia/x:free"


def test_index_mismatch_is_409(api, fake, monkeypatch):
    from app.config import get_settings
    monkeypatch.setenv("EMBED_MODEL", "different/model")
    get_settings.cache_clear()
    body = {"profile": make_profile().model_dump(), "filters": {"as_of": NOW.isoformat()}}
    r = api.post("/match", json=body)
    assert r.status_code == 409 and r.json()["error"] == "index_mismatch"


def test_config_error_is_500(api, monkeypatch):
    from app import openrouter
    from app.config import get_settings
    monkeypatch.setenv("OPENROUTER_API_KEY", "")
    get_settings.cache_clear()
    openrouter.set_client(None)       # real client: refuses before any network call
    r = api.post("/jd/parse", json={"text": (FX / "jd_senior_data_engineer.txt").read_text()})
    # no key -> rules-only profile, still 200 with a warning
    assert r.status_code == 200 and any("rules only" in w for w in r.json()["warnings"])
    body = {"profile": make_profile().model_dump(), "filters": {"as_of": NOW.isoformat()}}
    r = api.post("/match", json=body)
    assert r.status_code == 500 and r.json()["error"] == "config_error"


def test_admin_refresh_requires_token(api):
    assert api.post("/admin/refresh").status_code == 403
    assert api.post("/admin/refresh", headers={"X-Admin-Token": "wrong"}).status_code == 403
