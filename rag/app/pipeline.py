"""build_index: collect > normalise > enrich > dedupe > status > embed > upsert, plus index_report.json."""
from __future__ import annotations

import json
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import yaml

from .config import Settings, get_settings
from .dedupe import dedupe
from .enrich import enrich_postings
from .freshness import apply_status
from .normalise import RejectError, normalise
from .schemas import JobPosting, RawPosting
from .sources import get_source
from .sources.base import UpstreamSourceError
from .store import BaseStore, get_store


def collect(source_names: list[str], settings: Settings, limit: int | None = None,
            max_live_calls: int | None = None, log=print) -> tuple[list[RawPosting], dict]:
    raws: list[RawPosting] = []
    info: dict = {"per_source": {}, "errors": [], "snapshot": None}
    seeds_path = Path(settings.resources_dir) / "seeds.yaml"
    seeds = yaml.safe_load(seeds_path.read_text()) if seeds_path.exists() else {"queries": []}
    for name in source_names:
        src = get_source(name, settings)
        ok, why = src.available()
        if not ok:
            info["errors"].append(f"{name}: {why}")
            log(f"  - skip {name}: {why}")
            continue
        got: list[RawPosting] = []
        if name == "dataset":
            got, snap = src.load(limit=limit)
            info["snapshot"] = snap.isoformat()
        elif name == "manual":
            got = src.load_all()
        else:
            calls = 0
            for q in seeds.get("queries", []):
                for page in range(1, int(seeds.get("pages", 1)) + 1):
                    if max_live_calls is not None and calls >= max_live_calls:
                        break
                    try:
                        res = src.search(q["query"], q.get("location"), page, seeds.get("date_posted", "week"))
                        for r in res:
                            r.job_family = r.job_family or q.get("family")
                        got.extend(res)
                        calls += 1
                    except UpstreamSourceError as e:
                        info["errors"].append(str(e))
                        log(f"  ! {e}")
                        break
        info["per_source"][name] = len(got)
        log(f"  + {name}: {len(got)} raw postings")
        raws.extend(got)
    return raws, info


def ingest(raws: list[RawPosting], *, store: BaseStore, client, settings: Settings, use_llm: bool = True,
           now: datetime | None = None, log=print) -> dict:
    """Normalise -> enrich -> dedupe -> status -> embed -> upsert. Returns stats."""
    stats: dict = {}
    postings: list[JobPosting] = []
    seeds: dict[str, list[str]] = {}
    reject_reasons: Counter = Counter()
    for r in raws:
        try:
            p = normalise(r)
        except RejectError as e:
            reason = str(e).split(":")[0]
            reject_reasons[reason] += 1
            store.log_reject(None if not r.source_job_id else f"{r.source}:{r.source_job_id}", str(e), "normalise")
            continue
        seeds[p.job_uid] = r.skills_seed
        postings.append(p)
    stats["normalised"] = len(postings)
    stats["rejected_normalise"] = dict(reject_reasons)

    t0 = time.perf_counter()
    originals = {p.job_uid: p.description_original for p in postings}
    stats["enrich"] = enrich_postings(postings, client=client, use_llm=use_llm, seeds=seeds, settings=settings)
    for p in postings:
        assert originals[p.job_uid] == p.description_original, "description_original must never be modified"
    stats["enrich_seconds"] = round(time.perf_counter() - t0, 1)

    postings, merged = dedupe(postings)
    stats["duplicates_merged"] = merged
    stats["status"] = apply_status(postings, settings.freshness_days, now)
    log(f"  = {len(postings)} unique postings ({merged} duplicates merged); status {stats['status']}")

    t0 = time.perf_counter()
    vectors = client.embed([p.search_text for p in postings]) if postings else []
    stats["embed_seconds"] = round(time.perf_counter() - t0, 1)
    if vectors and not store.meta():
        store.reset(len(vectors[0]), settings.embed_model)
    if vectors:
        store.check_model(settings.embed_model, len(vectors[0]))
    written, rejected = store.upsert_postings(postings, vectors, settings.embed_model)
    stats["upserted"], stats["rejected_upsert"] = written, rejected
    stats["by_source"] = dict(Counter(p.primary.source for p in postings))
    stats["by_family"] = dict(Counter(p.job_family or "unknown" for p in postings))
    stats["by_seniority"] = dict(Counter(p.seniority for p in postings))
    stats["by_work_mode"] = dict(Counter(p.work_mode for p in postings))
    stats["linkedin_postings"] = sum(1 for p in postings if p.is_linkedin)
    return stats


def build_index(source_names: list[str] | None = None, *, limit: int | None = 5000, reset: bool = False,
                use_llm: bool = True, max_live_calls: int | None = None, client=None, store: BaseStore | None = None,
                settings: Settings | None = None, now: datetime | None = None, log=print) -> dict:
    s = settings or get_settings()
    store = store or get_store(s)
    if client is None:
        from .openrouter import get_client
        client = get_client()
    calls_before = getattr(client, "calls_made", 0)
    t_start = time.perf_counter()
    names = source_names or s.sources_list
    log(f"Collecting from: {', '.join(names)}")
    raws, info = collect(names, s, limit=limit, max_live_calls=max_live_calls, log=log)

    if reset:
        dims = s.embed_dimensions or 0
        probe = client.embed(["dimension probe"])[0]
        store.reset(len(probe) if probe else dims, s.embed_model)
        log(f"Index reset ({s.vector_backend}, {len(probe)} dims, {s.embed_model})")

    stats = ingest(raws, store=store, client=client, settings=s, use_llm=use_llm, now=now, log=log)
    report = {
        "built_at": datetime.now(timezone.utc).isoformat(),
        "embed_model": s.embed_model, "embed_dims": store.meta().get("embed_dims"),
        "vector_backend": s.vector_backend, "collection": s.qdrant_collection,
        "sources_requested": names, "collect": info, **stats,
        "points_in_index": store.count(),
        "ingestion_seconds": round(time.perf_counter() - t_start, 1),
        "model_calls": getattr(client, "calls_made", 0) - calls_before,
        "index_size_mb": round(_index_size_mb(s), 2),
    }
    out = Path(s.data_dir) / "index_report.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=1, default=str))
    log(f"Index report written: {out}")
    return report


def _index_size_mb(s: Settings) -> float:
    total = 0
    for sub in ("index", "postings"):
        d = Path(s.data_dir) / sub
        if d.exists():
            total += sum(f.stat().st_size for f in d.rglob("*") if f.is_file())
    return total / 1e6
