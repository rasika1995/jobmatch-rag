"""Incremental refresh (cron-able): pull live sources from seeds.yaml (budgeted), ingest without reset,
then re-apply freshness to every posting (mark closed/stale, delete > 90 days).
Usage (from rag/):  python scripts/refresh.py [--max-live-calls 20] [--expire-only]"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import get_settings  # noqa: E402
from app.freshness import compute_status, should_delete  # noqa: E402
from app.pipeline import build_index  # noqa: E402
from app.store import get_store  # noqa: E402


def expire(settings) -> dict:
    store = get_store(settings)
    counts = {"checked": 0, "status_changed": 0, "deleted": 0}
    to_delete = []
    for f in (Path(settings.data_dir) / "postings").glob("*.json"):
        job = store.load_artefact(f.stem)
        if not job or not store.get(job.job_uid):
            continue
        counts["checked"] += 1
        if should_delete(job) and job.primary.source != "linkedin_dataset":
            to_delete.append(job.job_uid)
            continue
        st = compute_status(job, settings.freshness_days)
        if st != job.status:
            job.status = st
            store.write_artefact(job)
            store.set_status(job.job_uid, st)
            counts["status_changed"] += 1
    if to_delete:
        store.delete(to_delete)
        counts["deleted"] = len(to_delete)
    return counts


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-live-calls", type=int, default=20)
    ap.add_argument("--expire-only", action="store_true")
    a = ap.parse_args()
    s = get_settings()
    if not a.expire_only:
        live = [n for n in s.sources_list if n in ("jsearch", "serpapi", "manual")]
        if live:
            rep = build_index(live, reset=False, max_live_calls=a.max_live_calls)
            print("ingested:", json.dumps({k: rep.get(k) for k in ("upserted", "duplicates_merged", "points_in_index")}))
        else:
            print("No live sources in JOB_SOURCES; only applying expiry.")
    print("expiry:", json.dumps(expire(s)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
