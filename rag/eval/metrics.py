"""Retrieval metrics (Layer A) and small aggregation helpers."""
from __future__ import annotations

import math
from collections import defaultdict


def relevant(grades: dict[str, int], min_grade: int = 1) -> set[str]:
    return {k for k, g in grades.items() if g >= min_grade}


def recall_at_k(ranked: list[str], rel: set[str], k: int) -> float:
    if not rel:
        return 0.0
    return len(set(ranked[:k]) & rel) / len(rel)


def hit_at_k(ranked: list[str], rel: set[str], k: int) -> float:
    return 1.0 if set(ranked[:k]) & rel else 0.0


def precision_at_k(ranked: list[str], rel: set[str], k: int) -> float:
    top = ranked[:k]
    return len(set(top) & rel) / k if k else 0.0


def mrr(ranked: list[str], rel: set[str]) -> float:
    for i, d in enumerate(ranked, 1):
        if d in rel:
            return 1.0 / i
    return 0.0


def ndcg_at_k(ranked: list[str], grades: dict[str, int], k: int) -> float:
    dcg = sum((2 ** grades.get(d, 0) - 1) / math.log2(i + 1) for i, d in enumerate(ranked[:k], 1))
    ideal = sorted(grades.values(), reverse=True)[:k]
    idcg = sum((2 ** g - 1) / math.log2(i + 1) for i, g in enumerate(ideal, 1))
    return dcg / idcg if idcg > 0 else 0.0


def per_query(ranked: list[str], grades: dict[str, int], ks=(5, 10, 20)) -> dict[str, float]:
    """Relevance threshold: grade >= 1 for recall/MRR/precision (known-item gold has grade 2)."""
    rel = relevant(grades, 1)
    out = {f"R@{k}": recall_at_k(ranked, rel, k) for k in ks}
    out.update({f"Hit@{k}": hit_at_k(ranked, rel, k) for k in ks})
    out["MRR"] = mrr(ranked, rel)
    out["nDCG@10"] = ndcg_at_k(ranked, grades, 10)
    out["P@10"] = precision_at_k(ranked, rel, 10)
    out["P@10(rel=2)"] = precision_at_k(ranked, relevant(grades, 2), 10)
    return out


def mean_rows(rows: list[dict[str, float]]) -> dict[str, float]:
    if not rows:
        return {}
    keys = rows[0].keys()
    return {k: round(sum(r[k] for r in rows) / len(rows), 4) for k in keys}


def by_segment(results: list[dict], segment_keys=("family", "seniority", "work_mode", "unusual_title")) -> dict:
    """results: [{jd_id, segment: {...}, metrics: {...}}] -> {"All": {...}, "family=data": {...}, ...}"""
    groups: dict[str, list[dict]] = defaultdict(list)
    for r in results:
        groups["All"].append(r["metrics"])
        for k in segment_keys:
            v = (r.get("segment") or {}).get(k)
            if v is not None:
                groups[f"{k}={v}"].append(r["metrics"])
    return {g: {"n": len(rows), **mean_rows(rows)} for g, rows in sorted(groups.items(), key=lambda kv: (kv[0] != "All", kv[0]))}


def percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    v = sorted(values)
    idx = (len(v) - 1) * p / 100
    lo, hi = math.floor(idx), math.ceil(idx)
    return round(v[lo] + (v[hi] - v[lo]) * (idx - lo), 1)
