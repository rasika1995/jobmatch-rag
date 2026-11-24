"""Stage 0 readiness check: one tiny call per model role + one availability check per job source.
Prints the T1 readiness log. Usage (from rag/):  python scripts/check_models.py"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import ConfigError, get_settings  # noqa: E402
from app.diagnostics import check_models  # noqa: E402
from app.store import get_store  # noqa: E402


def main() -> int:
    s = get_settings()
    try:
        s.require_key()
    except ConfigError as e:
        print(f"FAIL  config  {e}")
        return 2
    print("Running readiness checks (one tiny call per role; ~5 model calls)...\n")
    rows = check_models(s)
    ok, why = get_store(s).ping()
    rows.append({"role": "vector store", "slug": s.vector_backend, "ok": ok, "ms": 0, "notes": why})
    print("| Role / source | Slug or endpoint | OK? | Time (ms) | Notes / error |")
    print("|---|---|---|---|---|")
    for r in rows:
        notes = str(r["notes"]).replace("|", "/").replace("\n", " ")[:120]
        print(f"| {r['role']} | {r['slug']} | {'OK' if r['ok'] else 'FAIL'} | {r['ms']} | {notes} |")
    failed = [r for r in rows if not r["ok"] and not r["role"].startswith("job source")]
    print(f"\n{len(rows) - len(failed)} OK, {len(failed)} failed (job sources without keys are informational).")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
