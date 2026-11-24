"""Readiness checks (one tiny call per model role and per job source) and the /health report."""
from __future__ import annotations

import io
import json
import time
from datetime import datetime, timezone
from pathlib import Path

from .config import ConfigError, Settings, get_settings

DIAG_FILE = "diagnostics.json"


def _tiny_png() -> bytes:
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (220, 60), "white")
    ImageDraw.Draw(im).text((10, 20), "Python SQL AWS", fill="black")
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    return buf.getvalue()


def check_models(settings: Settings | None = None, client=None, include_sources: bool = True) -> list[dict]:
    s = settings or get_settings()
    rows: list[dict] = []
    try:
        s.require_key()
    except ConfigError as e:
        return [{"role": "config", "slug": "OPENROUTER_API_KEY", "ok": False, "ms": 0, "notes": str(e)}]
    if client is None:
        from .openrouter import OpenRouterClient
        client = OpenRouterClient(s)

    def run(role: str, slug: str, fn):
        t0 = time.perf_counter()
        try:
            note = fn()
            rows.append({"role": role, "slug": slug, "ok": True, "ms": round((time.perf_counter() - t0) * 1000), "notes": note})
        except Exception as e:  # noqa: BLE001
            rows.append({"role": role, "slug": slug, "ok": False, "ms": round((time.perf_counter() - t0) * 1000),
                         "notes": str(e)[:300]})

    stamp = datetime.now(timezone.utc).isoformat()   # defeats the response cache so the call is real
    run("embeddings", s.embed_model, lambda: f"{len(client.embed([f'readiness check {stamp}'])[0])} dims")
    seen = set()
    for role, slug in [("extraction (JSON)", s.extract_model), ("summary", s.summary_model),
                       ("rerank", s.rerank_model), ("explain", s.explain_model)]:
        if slug in seen:
            rows.append({"role": role, "slug": slug, "ok": next(r["ok"] for r in rows if r["slug"] == slug),
                         "ms": 0, "notes": "same slug as above"})
            continue
        seen.add(slug)
        run(role, slug, lambda slug=slug: str(client.chat_json(slug, "Reply with JSON only.",
                                                                f'Return {{"ok": true}} ({stamp})', max_tokens=50,
                                                                purpose="readiness")))
    run("vision OCR", s.vision_model,
        lambda: client.vision_text(_tiny_png(), f"Transcribe the text in this image. ({stamp})")[:60])

    if include_sources:
        from .sources import get_source
        for name in s.sources_list:
            src = get_source(name, s)
            ok, why = src.available()
            rows.append({"role": f"job source: {name}", "slug": name, "ok": ok, "ms": 0, "notes": why})

    Path(s.data_dir).mkdir(parents=True, exist_ok=True)
    (Path(s.data_dir) / DIAG_FILE).write_text(json.dumps({"checked_at": stamp, "rows": rows}, indent=1))
    return rows


def health(settings: Settings | None = None, store=None) -> dict:
    s = settings or get_settings()
    problems: list[dict] = []
    checks: dict = {}

    checks["openrouter_key"] = bool(s.openrouter_api_key.strip())
    if not checks["openrouter_key"]:
        problems.append({"code": "missing_key", "message": "OPENROUTER_API_KEY is not set.",
                         "fix": "Copy rag/.env.example to rag/.env, set the key, restart the API."})

    diag_path = Path(s.data_dir) / DIAG_FILE
    if diag_path.exists():
        diag = json.loads(diag_path.read_text())
        checks["models_checked_at"] = diag.get("checked_at")
        for r in diag.get("rows", []):
            if not r["ok"] and not r["role"].startswith("job source"):
                problems.append({"code": "model_unavailable", "message": f"{r['role']} model {r['slug']} failed: {r['notes'][:160]}",
                                 "fix": "Pick another slug from section 6 of the brief, update rag/.env, re-run scripts/check_models.py."})
    else:
        checks["models_checked_at"] = None

    from .sources import get_source
    srcs = {}
    for name in s.sources_list:
        try:
            ok, why = get_source(name, s).available()
        except Exception as e:  # noqa: BLE001
            ok, why = False, str(e)
        srcs[name] = {"ok": ok, "detail": why}
        if not ok and "budget" in why:
            problems.append({"code": "source_quota_exhausted", "message": f"Job source {name}: {why}",
                             "fix": "Wait for next month or raise SOURCE_MONTHLY_BUDGET_*; dataset results still work."})
    checks["sources"] = srcs

    try:
        if store is None:
            from .store import get_store
            store = get_store(s)
        ok, why = store.ping()
        checks["vector_store"] = {"ok": ok, "detail": why}
        if not ok:
            problems.append({"code": "vector_store_down", "message": why,
                             "fix": "Start Qdrant (docker compose up -d qdrant) or set VECTOR_BACKEND=memory."})
        meta = store.meta()
        checks["index"] = {"embed_model": meta.get("embed_model"), "embed_dims": meta.get("embed_dims"),
                           "points": store.count() if ok else None}
        if not meta:
            problems.append({"code": "no_index", "message": "No index has been built yet.",
                             "fix": "Run: python scripts/build_index.py --reset"})
        elif meta.get("embed_model") != s.embed_model:
            problems.append({"code": "index_mismatch",
                             "message": f"Index built with {meta.get('embed_model')}, config says {s.embed_model}.",
                             "fix": "Rebuild: python scripts/build_index.py --reset"})
    except Exception as e:  # noqa: BLE001
        problems.append({"code": "vector_store_down", "message": str(e), "fix": "Check VECTOR_BACKEND / QDRANT_URL."})

    rep = Path(s.data_dir) / "index_report.json"
    if rep.exists():
        built = json.loads(rep.read_text()).get("built_at")
        checks["last_refresh"] = built
        if built:
            age_h = (datetime.now(timezone.utc) - datetime.fromisoformat(built)).total_seconds() / 3600
            checks["index_age_hours"] = round(age_h, 1)
            live = [n for n in s.sources_list if n in ("jsearch", "serpapi")]
            if live and age_h > s.stale_index_hours:
                problems.append({"code": "index_stale", "message": f"Index last refreshed {age_h:.0f} h ago.",
                                 "fix": "Run: python scripts/refresh.py (or POST /admin/refresh)."})
    return {"status": "healthy" if not problems else "degraded", "checks": checks, "problems": problems}
