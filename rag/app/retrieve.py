"""Hybrid retrieval: dense (embed the profile-built query text) + BM25 over title+skills, with hard
payload filters applied inside the vector search. Generator out of the loop."""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

from rank_bm25 import BM25Okapi

from .config import Settings, get_settings
from .enrich import build_search_text
from .schemas import SENIORITY_ORDER, JDProfile, MatchFilters
from .store import BaseStore

TOKEN = re.compile(r"[a-z0-9+#.]+")


def tokens(text: str) -> list[str]:
    return [t.strip(".") for t in TOKEN.findall((text or "").lower()) if t.strip(".")]


def query_text(profile: JDProfile) -> str:
    return build_search_text(profile.title_canonical or profile.title, profile.seniority, profile.must_have_skills,
                             profile.nice_to_have_skills, profile.summary, profile.job_family)


def seniority_band(level: str, band: int | None) -> list[str] | None:
    if band is None or level not in SENIORITY_ORDER:
        return None
    i = SENIORITY_ORDER.index(level)
    return SENIORITY_ORDER[max(0, i - band): i + band + 1]


def build_filter(profile: JDProfile, f: MatchFilters, settings: Settings) -> dict:
    now = f.as_of or datetime.now(timezone.utc)
    days = f.posted_within_days or settings.freshness_days
    flt: dict = {"status": "open", "posted_after": int((now - timedelta(days=days)).timestamp()),
                 "snapshot_max_age_days": days}
    if f.as_of:
        flt["posted_before"] = int(now.timestamp())
    if f.countries:
        flt["country_codes"] = [c.upper() for c in f.countries]
    if f.work_modes:
        flt["work_modes"] = list(f.work_modes)
    band = seniority_band(profile.seniority, f.seniority_band)
    if band:
        flt["seniorities"] = band
    if f.linkedin_only:
        flt["is_linkedin"] = True
    return flt


def bm25_doc(pl: dict) -> list[str]:
    return tokens(pl.get("title_canonical", "")) * 2 + tokens(" ".join(pl.get("skills") or []))


def bm25_query(profile: JDProfile) -> list[str]:
    return (tokens(profile.title_canonical or profile.title) * 2 + tokens(" ".join(profile.must_have_skills)) * 2
            + tokens(" ".join(profile.nice_to_have_skills)))


def retrieve(profile: JDProfile, filters: MatchFilters, *, store: BaseStore, client, settings: Settings | None = None,
             k_dense: int = 100, k_bm25: int = 100, mode: str = "hybrid", query_vector: list[float] | None = None,
             extra_filter: dict | None = None) -> list[dict]:
    """-> candidates [{payload, dense, bm25, dense_rank, bm25_rank, fused}] sorted by fused desc.
    mode: hybrid | dense | bm25."""
    s = settings or get_settings()
    flt = build_filter(profile, filters, s)
    if extra_filter:
        flt.update(extra_filter)
    cands: dict[str, dict] = {}

    if mode in ("hybrid", "dense"):
        if query_vector is None:
            query_vector = client.embed([query_text(profile)])[0]
        store.check_model(s.embed_model, len(query_vector))
        for rank, (pl, score) in enumerate(store.search(query_vector, flt, k_dense), 1):
            cands[pl["job_uid"]] = {"payload": pl, "dense": score, "dense_rank": rank, "bm25": 0.0, "bm25_rank": None}

    if mode in ("hybrid", "bm25"):
        pool = store.scroll(flt, limit=5000)
        if pool:
            bm = BM25Okapi([bm25_doc(pl) or ["_"] for pl in pool])
            scores = bm.get_scores(bm25_query(profile) or ["_"])
            order = sorted(range(len(pool)), key=lambda i: -scores[i])[:k_bm25]
            for rank, i in enumerate(order, 1):
                if scores[i] <= 0:
                    break
                pl = pool[i]
                c = cands.setdefault(pl["job_uid"], {"payload": pl, "dense": 0.0, "dense_rank": None})
                c["bm25"], c["bm25_rank"] = float(scores[i]), rank

    # Reciprocal Rank Fusion (k=60), normalised so a doc ranked #1 in both lists scores 1.0
    alpha = s.hybrid_alpha
    max_rrf = alpha / 61 + (1 - alpha) / 61 if mode == "hybrid" else 1 / 61
    for c in cands.values():
        r = 0.0
        if c.get("dense_rank"):
            r += (alpha if mode == "hybrid" else 1.0) / (60 + c["dense_rank"])
        if c.get("bm25_rank"):
            r += ((1 - alpha) if mode == "hybrid" else 1.0) / (60 + c["bm25_rank"])
        c["fused"] = r / max_rrf
        c.setdefault("bm25", 0.0)
        c.setdefault("bm25_rank", None)
    return sorted(cands.values(), key=lambda c: -c["fused"])
