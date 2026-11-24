"""LinkedIn job-search deep links built from a JDProfile. These are STRINGS the user opens in their own
browser; the system never fetches them. f_TPR / f_WT are observed (undocumented) parameters."""
from __future__ import annotations

from urllib.parse import urlencode

from .schemas import JDProfile

BASE = "https://www.linkedin.com/jobs/search/"
WT = {"onsite": "1", "remote": "2", "hybrid": "3"}


def tpr(days: int | None) -> str | None:
    if not days:
        return None
    return f"r{int(days) * 86400}"


def build_links(profile: JDProfile, posted_within_days: int | None = 7) -> list[dict]:
    title = profile.title_canonical or profile.title
    skills = " ".join(profile.must_have_skills[:3])
    loc = None
    if profile.location:
        loc = ", ".join(p for p in (profile.location.city, profile.location.country_code) if p) or profile.location.raw
    variants = [
        ("Title + top skills", f"{title} {skills}".strip(), loc, profile.work_mode),
        ("Title only", title, loc, profile.work_mode),
        ("Remote, any location", title, None, "remote"),
    ]
    out, seen = [], set()
    for label, kw, location, mode in variants:
        params = {"keywords": kw}
        if location:
            params["location"] = location
        t = tpr(posted_within_days)
        if t:
            params["f_TPR"] = t
        if mode in WT:
            params["f_WT"] = WT[mode]
        url = BASE + "?" + urlencode(params)
        if url not in seen:
            seen.add(url)
            out.append({"label": label, "url": url})
    return out
