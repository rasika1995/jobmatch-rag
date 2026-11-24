"""Build the gold set (brief section 7.4) from the postings already in the index.

1) Known-item set: pick postings stratified by job family; the LLM rewrites each as a NEW JD for a similar
   role at a fictional company (different wording/order/boilerplate; same role, seniority, core skills,
   location). The source posting is the gold answer (grade 2).
2) Graded set (optional --graded FILE.json with [{jd_id, text, segment?}]): pool the top 20 from BM25-only,
   dense-only and hybrid; an LLM judge pre-labels 0/1/2; every label is marked for human review.

Usage (from rag/):
    python -m eval.build_gold --known-items 60
    python -m eval.build_gold --graded data/gold/graded_jds.json --pool 20
"""
from __future__ import annotations

import argparse
import json
import random
import re
from collections import defaultdict
from pathlib import Path

from pydantic import BaseModel

from app.config import get_settings
from app.jd_parse import NotAJD, profile_from_text
from app.openrouter import get_client
from app.rank import feature_rerank
from app.retrieve import retrieve
from app.schemas import MatchFilters
from app.store import get_store

REWRITE_SYSTEM = (
    "Rewrite the job posting below as a NEW job description for a similar role at a different, fictional company. "
    "Change the wording, sentence order and company boilerplate. Keep the same role, seniority, core required skills, "
    "location and work mode. Do not copy sentences verbatim. Do not mention the original company. 150-300 words. "
    "Return JSON {\"jd\": str}."
)
UNUSUAL = re.compile(r"(ninja|rockstar|wizard|guru|hero|champion|evangelist|jedi|hacker)", re.I)


class Rewrite(BaseModel):
    jd: str


class Judge(BaseModel):
    items: list[dict]


JUDGE_SYSTEM = (
    "Label how well each job posting matches the target job description. 2 = strong match (same role family, "
    "compatible seniority, at least 70% of must-have skills); 1 = partial; 0 = not relevant. "
    "Return JSON {\"items\": [{\"n\": int, \"grade\": 0|1|2}]} for every n."
)


def gold_dir() -> Path:
    d = Path(get_settings().data_dir) / "gold"
    d.mkdir(parents=True, exist_ok=True)
    return d


def load(path: Path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def known_items(n: int, seed: int = 42, log=print) -> int:
    s, store, client = get_settings(), get_store(), get_client()
    payloads = store.scroll({"status": "open"}, limit=100000)
    by_fam: dict[str, list[dict]] = defaultdict(list)
    for pl in payloads:
        if len(pl.get("skills") or []) >= 3:
            by_fam[pl.get("job_family") or "other"].append(pl)
    rng = random.Random(seed)
    picks: list[dict] = []
    fams = sorted(by_fam)
    while len(picks) < n and any(by_fam.values()):
        for f in fams:
            if by_fam[f] and len(picks) < n:
                picks.append(by_fam[f].pop(rng.randrange(len(by_fam[f]))))
    gold_path, qrels_path = gold_dir() / "gold_jds.json", gold_dir() / "qrels.json"
    gold, qrels = load(gold_path, []), load(qrels_path, {})
    have = {g["jd_id"] for g in gold}
    added = 0
    for i, pl in enumerate(picks, 1):
        jd_id = f"KI-{pl['job_uid'][:8]}"
        if jd_id in have:
            continue
        job = store.load_artefact(pl["job_uid"])
        if not job:
            continue
        rw: Rewrite = client.chat_json(s.extract_model, REWRITE_SYSTEM,
                                       f"Title: {job.title_original}\nLocation: {job.location.label()}\n\n{job.description_original[:5000]}",
                                       schema=Rewrite, max_tokens=900, purpose="gold_rewrite")
        try:
            profile, _ = profile_from_text(rw.jd)
        except NotAJD as e:
            log(f"  skip {jd_id}: rewrite rejected ({e})")
            continue
        as_of = max(job.primary.fetched_at, job.posted_at or job.primary.fetched_at)
        gold.append({"jd_id": jd_id, "kind": "known_item", "text": rw.jd, "profile": profile.model_dump(mode="json"),
                     "segment": {"family": pl.get("job_family") or "other", "seniority": job.seniority,
                                 "work_mode": job.work_mode, "unusual_title": bool(UNUSUAL.search(job.title_original))},
                     "as_of": as_of.isoformat(), "source_job_uid": job.job_uid})
        qrels[jd_id] = {job.job_uid: 2}
        added += 1
        log(f"  [{i}/{len(picks)}] {jd_id}: {job.title_original} ({pl.get('job_family')})")
        gold_path.write_text(json.dumps(gold, indent=1))
        qrels_path.write_text(json.dumps(qrels, indent=1))
    return added


def graded(path: Path, pool_k: int = 20, log=print) -> int:
    s, store, client = get_settings(), get_store(), get_client()
    items = json.loads(path.read_text(encoding="utf-8"))
    gold_path, qrels_path = gold_dir() / "gold_jds.json", gold_dir() / "qrels.json"
    gold, qrels = load(gold_path, []), load(qrels_path, {})
    review = load(gold_dir() / "review_queue.json", {})
    for it in items:
        jd_id = it["jd_id"]
        profile, _ = profile_from_text(it["text"])
        f = MatchFilters(seniority_band=None, posted_within_days=3650)
        pooled: dict[str, dict] = {}
        for mode in ("bm25", "dense", "hybrid"):
            cands = feature_rerank(profile, retrieve(profile, f, store=store, client=client, settings=s, mode=mode), s)
            for c in cands[:pool_k]:
                pooled.setdefault(c["payload"]["job_uid"], c["payload"])
        pool = list(pooled.values())
        lines = [f"[{i}] {pl['title_original']} | {pl['company']} | {pl['seniority']} | skills: {', '.join(pl['skills'][:12])}"
                 for i, pl in enumerate(pool, 1)]
        target = f"{profile.title} ({profile.seniority}); must: {', '.join(profile.must_have_skills)}"
        j: Judge = client.chat_json(s.rerank_model, JUDGE_SYSTEM, f"Target: {target}\n\n" + "\n".join(lines),
                                    schema=Judge, max_tokens=40 * len(pool) + 100, purpose="gold_judge")
        grades = {pool[x["n"] - 1]["job_uid"]: int(x["grade"]) for x in j.items if 1 <= x.get("n", 0) <= len(pool)}
        qrels[jd_id] = grades
        review[jd_id] = {"status": "llm_prelabelled", "check": "hand-check every grade 2 and a sample of the rest"}
        gold = [g for g in gold if g["jd_id"] != jd_id] + [{
            "jd_id": jd_id, "kind": "graded", "text": it["text"], "profile": profile.model_dump(mode="json"),
            "segment": it.get("segment") or {"family": profile.job_family, "seniority": profile.seniority,
                                              "work_mode": profile.work_mode, "unusual_title": bool(UNUSUAL.search(profile.title))},
            "as_of": None}]
        log(f"  {jd_id}: pooled {len(pool)}, grade-2: {sum(1 for g in grades.values() if g == 2)}")
    gold_path.write_text(json.dumps(gold, indent=1))
    qrels_path.write_text(json.dumps(qrels, indent=1))
    (gold_dir() / "review_queue.json").write_text(json.dumps(review, indent=1))
    return len(items)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--known-items", type=int, default=0)
    ap.add_argument("--graded", type=Path, default=None)
    ap.add_argument("--pool", type=int, default=20)
    a = ap.parse_args()
    get_settings().require_key()
    if a.known_items:
        print(f"Known-item rewrites: {known_items(a.known_items)} added")
    if a.graded:
        print(f"Graded JDs labelled: {graded(a.graded, a.pool)} (LLM pre-labels; hand-check them)")
    if not a.known_items and not a.graded:
        ap.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
