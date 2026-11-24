"""Run the ingestion pipeline. Usage (from rag/):
    python scripts/build_index.py --reset --sources dataset --limit 5000
    python scripts/build_index.py --sources jsearch --max-live-calls 10      (incremental, budgeted)
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import ConfigError, get_settings  # noqa: E402
from app.pipeline import build_index  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sources", default=None, help="comma list (default: JOB_SOURCES)")
    ap.add_argument("--limit", type=int, default=5000, help="max dataset postings (stratified)")
    ap.add_argument("--reset", action="store_true", help="drop and recreate the collection first")
    ap.add_argument("--no-llm", action="store_true", help="dictionary-only skill extraction (no extraction calls)")
    ap.add_argument("--max-live-calls", type=int, default=None, help="cap calls per live source this run")
    a = ap.parse_args()
    s = get_settings()
    try:
        s.require_key()
    except ConfigError as e:
        print(f"FAIL  config  {e}")
        return 2
    names = a.sources.split(",") if a.sources else None
    rep = build_index(names, limit=a.limit, reset=a.reset, use_llm=not a.no_llm, max_live_calls=a.max_live_calls)
    keys = ["points_in_index", "normalised", "rejected_normalise", "duplicates_merged", "upserted", "rejected_upsert",
            "status", "by_source", "linkedin_postings", "ingestion_seconds", "model_calls", "index_size_mb"]
    print(json.dumps({k: rep.get(k) for k in keys}, indent=1, default=str))
    print("enrich:", json.dumps({k: v for k, v in rep["enrich"].items() if k != "unknown_skills"}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
