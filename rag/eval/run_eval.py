"""One command for Layers A, B and C (brief section 10). Writes data/reports/eval_<ts>.json and .md,
with per-JD results and a diff against the previous report.

    python -m eval.run_eval --layers A            # retrieval only, LLM out of the loop (cheap: batched embeddings)
    python -m eval.run_eval --layers A,B,C --sample 20
    python -m eval.run_eval --layers A --mode bm25 --label "bm25-only"
"""
from __future__ import annotations

import argparse
import json
import random
import time
from datetime import datetime, timezone
from pathlib import Path

from app.config import get_settings
from app.openrouter import get_client
from app.rank import cap_per_company, feature_rerank
from app.retrieve import query_text, retrieve
from app.schemas import JDProfile, MatchFilters, MatchRequest
from app.server import match_jobs
from app.skills import get_dictionary
from app.store import get_store, matches_filter
from app.summarise import build_facts, validate_summary

from .metrics import by_segment, mean_rows, per_query, percentile


def _gold() -> tuple[list[dict], dict]:
    d = Path(get_settings().data_dir) / "gold"
    gold = json.loads((d / "gold_jds.json").read_text(encoding="utf-8"))
    qrels = json.loads((d / "qrels.json").read_text(encoding="utf-8"))
    return [g for g in gold if g["jd_id"] in qrels], qrels


def _filters(g: dict, window: int, band: int | None) -> MatchFilters:
    as_of = datetime.fromisoformat(g["as_of"]) if g.get("as_of") else None
    return MatchFilters(as_of=as_of, posted_within_days=window, seniority_band=band)


# ---------------------------------------------------------------- Layer A
def layer_a(gold, qrels, mode: str, window: int, band: int | None, k: int = 20, log=print) -> dict:
    s, store, client = get_settings(), get_store(), get_client()
    calls0 = getattr(client, "calls_made", 0)
    profiles = [JDProfile.model_validate(g["profile"]) for g in gold]
    vectors = client.embed([query_text(p) for p in profiles]) if mode != "bm25" else [None] * len(profiles)   # batched
    rows = []
    for g, prof, vec in zip(gold, profiles, vectors):
        cands = retrieve(prof, _filters(g, window, band), store=store, client=client, settings=s, mode=mode,
                         query_vector=vec)
        ranked = [c["payload"]["job_uid"] for c in cap_per_company(feature_rerank(prof, cands, s), s.results_per_company)][:k]
        rows.append({"jd_id": g["jd_id"], "kind": g["kind"], "segment": g.get("segment"),
                     "metrics": per_query(ranked, qrels[g["jd_id"]]), "top10": ranked[:10],
                     "gold": [u for u, gr in qrels[g["jd_id"]].items() if gr >= 1]})
    log(f"  Layer A: {len(rows)} JDs, mode={mode}, model calls={getattr(client, 'calls_made', 0) - calls0}")
    return {"mode": mode, "window_days": window, "seniority_band": band, "by_segment": by_segment(rows), "per_jd": rows,
            "model_calls": getattr(client, "calls_made", 0) - calls0}


# ---------------------------------------------------------------- Layers B + C
def layer_bc(gold, qrels, sample: int, window: int, band: int | None, rerank: bool, log=print) -> tuple[dict, dict]:
    s, store, client = get_settings(), get_store(), get_client()
    d = get_dictionary()
    rng = random.Random(7)
    picks = rng.sample(gold, min(sample, len(gold)))
    faithful_skills = total_skills = 0
    filter_viol = total_results = 0
    summary_modes: dict[str, int] = {}
    summary_cite_ok = summary_cites = 0
    lat: dict[str, list[float]] = {"total": []}
    calls_per = []
    p10, p10_2 = [], []
    for g in picks:
        prof = JDProfile.model_validate(g["profile"])
        f = _filters(g, window, band)
        if prof.work_mode in ("remote", "hybrid", "onsite"):
            f.work_modes = [prof.work_mode]
        c0, t0 = getattr(client, "calls_made", 0), time.perf_counter()
        res = match_jobs(MatchRequest(profile=prof, filters=f, k=10, use_llm_rerank=rerank), store=store, client=client,
                         settings=s, use_llm_summary=True)
        lat["total"].append((time.perf_counter() - t0) * 1000)
        for k_, v in res.timings_ms.items():
            lat.setdefault(k_, []).append(v)
        calls_per.append(getattr(client, "calls_made", 0) - c0 + 1)   # +1: query embedding is cached on re-run
        ranked = [r.job.job_uid for r in res.results]
        grades = qrels[g["jd_id"]]
        pq = per_query(ranked, grades)
        p10.append(pq["P@10"])
        p10_2.append(pq["P@10(rel=2)"])
        from app.retrieve import build_filter
        flt = build_filter(prof, f, s)
        for r in res.results:
            total_results += 1
            pl = store.get(r.job.job_uid) or {}
            if not matches_filter(pl, flt):
                filter_viol += 1
            for sk in r.matched_skills:
                total_skills += 1
                faithful_skills += int(d.grounded(sk, r.job.description_original))
        if res.summary:
            summary_modes[res.summary.mode] = summary_modes.get(res.summary.mode, 0) + 1
            for c in res.summary.citations:
                summary_cites += 1
                summary_cite_ok += int(1 <= c <= len(res.results))
    # validator catch rate on planted errors (no model calls)
    caught = planted = 0
    if picks:
        prof = JDProfile.model_validate(picks[0]["profile"])
        res = match_jobs(MatchRequest(profile=prof, filters=_filters(picks[0], window, None), k=10), store=store,
                         client=client, settings=s, use_llm_summary=False)
        if res.results:
            facts = build_facts(prof, res.results, s.summary_top_k)
            base = f"There are {len(res.results)} matches [1]."
            for bad in [" Also consider Globex Industries [1].", " Most also want COBOL [1].", " 87 are remote.",
                        " See [99].", " Microsoft is hiring too."]:
                planted += 1
                caught += int(bool(validate_summary(base + bad, facts)))
    n = len(picks)
    b = {"sample_size": n,
         "precision@10_rel>=1": round(sum(p10) / max(1, n), 4), "precision@10_rel=2": round(sum(p10_2) / max(1, n), 4),
         "explanation_faithfulness": round(faithful_skills / max(1, total_skills), 4),
         "filter_violation_rate": round(filter_viol / max(1, total_results), 4),
         "summary_modes": summary_modes,
         "summary_fallback_rate": round(summary_modes.get("template", 0) / max(1, sum(summary_modes.values())), 4),
         "summary_citation_validity": round(summary_cite_ok / max(1, summary_cites), 4),
         "validator_catch_rate": f"{caught}/{planted}",
         "llm_rerank": rerank,
         "not_measured_here": ["summary faithfulness by LLM judge", "freshness after 24h / dead-link rate",
                               "wrong-job rate (manual trust check)", "abstention quality on junk JDs"]}
    rep = {}
    rp = Path(s.data_dir) / "index_report.json"
    if rp.exists():
        rep = json.loads(rp.read_text())
    cpm = sum(calls_per) / max(1, len(calls_per))
    c = {"latency_ms": {k_: {"p50": percentile(v, 50), "p95": percentile(v, 95)} for k_, v in lat.items()},
         "model_calls_per_match_mean": round(cpm, 2),
         "matches_per_minute_under_cap": round(s.requests_per_minute / max(1.0, cpm), 1),
         "ingestion_seconds": rep.get("ingestion_seconds"), "index_size_mb": rep.get("index_size_mb"),
         "points_in_index": rep.get("points_in_index"), "ingestion_model_calls": rep.get("model_calls")}
    log(f"  Layers B/C: {n} matches sampled")
    return b, c


# ---------------------------------------------------------------- report
def to_markdown(r: dict) -> str:
    out = [f"# Evaluation report — {r['created_at']}", "", f"Label: **{r.get('label') or '-'}** · index: "
           f"{r['index'].get('embed_model')} · {r['index'].get('points')} postings · gold JDs: {r['gold_size']}", ""]
    if "A" in r:
        a = r["A"]
        out += [f"## Layer A — retrieval (mode={a['mode']}, window={a['window_days']} d, seniority band={a['seniority_band']})",
                "", "| Segment | n | R@5 | R@10 | R@20 | MRR | nDCG@10 |", "|---|---|---|---|---|---|---|"]
        for seg, m in a["by_segment"].items():
            out.append(f"| {seg} | {m['n']} | {m['R@5']:.3f} | {m['R@10']:.3f} | {m['R@20']:.3f} | {m['MRR']:.3f} | {m['nDCG@10']:.3f} |")
        out.append("")
    if "B" in r:
        out += ["## Layer B — match quality", "", "| Metric | Value |", "|---|---|"]
        out += [f"| {k} | {v} |" for k, v in r["B"].items()]
        out.append("")
    if "C" in r:
        out += ["## Layer C — operations", "", "| Metric | Value |", "|---|---|"]
        out += [f"| {k} | {json.dumps(v) if isinstance(v, dict) else v} |" for k, v in r["C"].items()]
        out.append("")
    if r.get("diff"):
        d = r["diff"]
        out += ["## Changes vs previous report", "", f"Previous: {d['previous']}",
                f"- Improved (Hit@10 0→1): {', '.join(d['improved']) or 'none'}",
                f"- Regressed (Hit@10 1→0): {', '.join(d['regressed']) or 'none'}", ""]
    return "\n".join(out)


def diff_previous(rep_dir: Path, current: dict) -> dict | None:
    prev = sorted(rep_dir.glob("eval_*.json"))
    if not prev or "A" not in current:
        return None
    old = json.loads(prev[-1].read_text())
    if "A" not in old:
        return None
    o = {r["jd_id"]: r["metrics"]["Hit@10"] for r in old["A"]["per_jd"]}
    n = {r["jd_id"]: r["metrics"]["Hit@10"] for r in current["A"]["per_jd"]}
    return {"previous": prev[-1].name,
            "improved": sorted(k for k in n if k in o and n[k] > o[k]),
            "regressed": sorted(k for k in n if k in o and n[k] < o[k])}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--layers", default="A")
    ap.add_argument("--mode", default="hybrid", choices=["hybrid", "dense", "bm25"])
    ap.add_argument("--window", type=int, default=3650, help="posted-within days for Layer A (ranking, not freshness)")
    ap.add_argument("--band", type=int, default=None, help="seniority band filter for Layer A (default off)")
    ap.add_argument("--sample", type=int, default=20, help="JDs sampled for Layers B/C")
    ap.add_argument("--rerank", action="store_true", help="use the LLM rerank in Layer B")
    ap.add_argument("--label", default="")
    a = ap.parse_args()
    s = get_settings()
    gold, qrels = _gold()
    store = get_store()
    report: dict = {"created_at": datetime.now(timezone.utc).isoformat(), "label": a.label, "gold_size": len(gold),
                    "index": {"embed_model": store.meta().get("embed_model"), "points": store.count()},
                    "config": {"hybrid_alpha": s.hybrid_alpha, "min_match_score": s.min_match_score}}
    layers = {x.strip().upper() for x in a.layers.split(",")}
    if "A" in layers:
        report["A"] = layer_a(gold, qrels, a.mode, a.window, a.band)
    if layers & {"B", "C"}:
        b, c = layer_bc(gold, qrels, a.sample, a.window, a.band, a.rerank)
        if "B" in layers:
            report["B"] = b
        if "C" in layers:
            report["C"] = c
    rep_dir = Path(s.data_dir) / "reports"
    rep_dir.mkdir(parents=True, exist_ok=True)
    report["diff"] = diff_previous(rep_dir, report)
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
    (rep_dir / f"eval_{ts}.json").write_text(json.dumps(report, indent=1, default=str))
    md = to_markdown(report)
    (rep_dir / f"eval_{ts}.md").write_text(md, encoding="utf-8")
    print(md)
    print(f"\nSaved: {rep_dir / f'eval_{ts}.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
