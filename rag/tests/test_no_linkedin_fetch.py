"""Compliance fence (E1.4): no component may request a linkedin.com host."""
import ast
import json
from pathlib import Path

import pytest

from app.sources.base import UpstreamSourceError, guarded_get, is_linkedin_url
from app.sources.jsearch import parse_jsearch
from app.sources.serpapi_jobs import parse_serpapi

APP = Path(__file__).resolve().parents[1] / "app"
FX = Path(__file__).parent / "fixtures"
HTTP_CALLS = {"get", "post", "request", "stream", "urlopen", "Client", "AsyncClient"}


def test_guarded_get_refuses_linkedin():
    for url in ("https://www.linkedin.com/jobs/view/1/", "https://linkedin.com/jobs", "https://uk.linkedin.com/x"):
        with pytest.raises(UpstreamSourceError, match="forbidden"):
            guarded_get("test", url)


def test_no_module_passes_a_linkedin_literal_to_an_http_call():
    """Static check: no http call anywhere in app/ is given a string literal containing linkedin.com."""
    offenders = []
    for py in APP.rglob("*.py"):
        tree = ast.parse(py.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                fn = node.func
                name = fn.attr if isinstance(fn, ast.Attribute) else getattr(fn, "id", "")
                if name in HTTP_CALLS:
                    for arg in list(node.args) + [k.value for k in node.keywords]:
                        for sub in ast.walk(arg):
                            if isinstance(sub, ast.Constant) and isinstance(sub.value, str) and "linkedin.com" in sub.value:
                                offenders.append(f"{py.name}:{node.lineno}")
    assert not offenders, f"HTTP calls with linkedin.com literals: {offenders}"


def test_connectors_use_guarded_get_only():
    for name in ("jsearch.py", "serpapi_jobs.py", "dataset.py", "manual.py"):
        src = (APP / "sources" / name).read_text()
        assert "httpx.get(" not in src and "requests." not in src, f"{name} must use guarded_get"


def test_linkedin_links_are_strings_only():
    src = (APP / "linkedin_links.py").read_text()
    assert "httpx" not in src and "requests" not in src and "urlopen" not in src


def test_parsers_flag_linkedin_correctly():
    js = parse_jsearch(json.loads((FX / "jsearch_response.json").read_text()))
    assert js[0].is_linkedin and is_linkedin_url(js[0].url)
    assert not js[1].is_linkedin
    sp = parse_serpapi(json.loads((FX / "serpapi_response.json").read_text()))
    assert sp[0].is_linkedin and sp[0].posted_at_raw   # "3 days ago" resolved to a timestamp
