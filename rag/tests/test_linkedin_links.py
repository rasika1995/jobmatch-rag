from urllib.parse import parse_qs, urlparse

from app.linkedin_links import build_links
from tests.conftest import make_profile


def test_links_built_from_profile():
    links = build_links(make_profile(), posted_within_days=7)
    assert len(links) == 3
    q = parse_qs(urlparse(links[0]["url"]).query)
    assert urlparse(links[0]["url"]).hostname == "www.linkedin.com"
    assert q["keywords"] == ["data engineer Python SQL Apache Spark"]
    assert q["location"] == ["London, GB"] and q["f_TPR"] == ["r604800"] and q["f_WT"] == ["3"]
    assert parse_qs(urlparse(links[2]["url"]).query)["f_WT"] == ["2"]


def test_no_location_no_time_filter():
    links = build_links(make_profile(location=None, work_mode="unknown"), posted_within_days=None)
    q = parse_qs(urlparse(links[0]["url"]).query)
    assert "location" not in q and "f_TPR" not in q and "f_WT" not in q
