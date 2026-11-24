"""FastAPI service used by BOTH the UI and the evaluator.

POST /jd/parse  GET|POST /match  GET /jobs/{job_uid}  GET /health  GET /examples  POST /admin/refresh
Errors: config_error (500), upstream_model_error (502), upstream_source_error (502), index_mismatch (409), not_a_jd (422).
"""
from __future__ import annotations

import threading
import time
from pathlib import Path

from fastapi import BackgroundTasks, FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .config import ConfigError, Settings, get_settings
from .diagnostics import health as health_report
from .explain import evidence_span, llm_rationale, matched_and_missing
from .jd_parse import NotAJD, extract_text, profile_from_text
from .linkedin_links import build_links
from .openrouter import UpstreamModelError, get_client
from .rank import cap_per_company, feature_rerank, llm_rerank
from .retrieve import retrieve
from .schemas import Abstain, JobPosting, MatchRequest, MatchResponse, MatchResult, ParseResponse
from .sources.base import UpstreamSourceError
from .store import IndexMismatch, get_store
from .summarise import summarise


# ---------------------------------------------------------------- core match (shared by API + eval)
def _suggestions(req: MatchRequest) -> list[str]:
    f, out = req.filters, []
    if f.work_modes:
        out.append("Remove the work-mode filter.")
    if f.countries:
        out.append("Remove the location filter or add more countries.")
    if (f.posted_within_days or 30) < 30:
        out.append("Widen 'posted within' to 30 days.")
    if f.seniority_band is not None:
        out.append("Widen or turn off the seniority band.")
    if f.linkedin_only:
        out.append("Turn off 'LinkedIn only'.")
    out.append("Remove a must-have skill from the profile chips.")
    return out


def match_jobs(req: MatchRequest, *, store=None, client=None, settings: Settings | None = None,
               use_llm_summary: bool | None = None) -> MatchResponse:
    s = settings or get_settings()
    store = store or get_store(s)
    client = client or get_client()
    t: dict[str, float] = {}
    notices: list[str] = []
    profile = req.profile

    t0 = time.perf_counter()
    cands = retrieve(profile, req.filters, store=store, client=client, settings=s)
    t["retrieve"] = (time.perf_counter() - t0) * 1000

    # fail closed: drop anything that cannot name its source + URL, or whose artefact is missing
    t0 = time.perf_counter()
    sourced = []
    for c in cands:
        pl = c["payload"]
        if not (pl.get("primary_url") and pl.get("primary_source") and pl.get("fetched_at")):
            continue
        job = store.load_artefact(pl["job_uid"])
        if job is None or not job.sources:
            continue
        c["job"] = job
        sourced.append(c)
    dropped = len(cands) - len(sourced)
    if dropped:
        notices.append(f"{dropped} candidates were dropped because their provenance could not be resolved.")
    ranked = feature_rerank(profile, sourced, s)
    if req.use_llm_rerank and ranked:
        ranked = llm_rerank(profile, ranked, client, s)
    ranked = cap_per_company(ranked, s.results_per_company)
    t["rerank"] = (time.perf_counter() - t0) * 1000

    links = build_links(profile, req.filters.posted_within_days or 7)
    index_info = {"embed_model": store.meta().get("embed_model"), "points": store.count()}

    if not ranked:
        return MatchResponse(profile=profile, results=[], summary=None, linkedin_search_links=links,
                             abstain=Abstain(reason="No open postings match this profile with the current filters.",
                                             suggestions=_suggestions(req)),
                             notices=notices, timings_ms={k: round(v, 1) for k, v in t.items()}, index=index_info)

    top = ranked[:req.k]
    if all(c["label"] == "weak" for c in top):
        top = top[:3]
        notices.append("Only weak matches were found: showing the top 3, clearly marked. Try relaxing a filter.")

    t0 = time.perf_counter()
    results: list[MatchResult] = []
    for i, c in enumerate(top, 1):
        job: JobPosting = c["job"]
        matched, missing = matched_and_missing(profile, job)
        ev = evidence_span(job, matched)
        rationale = None
        if req.explain_with_llm and i <= 5:
            rationale = llm_rationale(profile, job, matched, missing, ev, client, s)
        breakdown = {"dense": round(c.get("dense", 0.0), 4), "bm25": round(c.get("bm25", 0.0), 4),
                     "fused": round(c["fused"], 4), "coverage": round(c["coverage"], 4),
                     "seniority": round(c["seniority"], 4)}
        if "llm_rerank" in c:
            breakdown["llm_rerank"] = round(c["llm_rerank"], 4)
        results.append(MatchResult(job=job, rank=i, score=round(c["score"], 4), score_breakdown=breakdown,
                                   label=c["label"], matched_skills=matched, missing_must_haves=missing,
                                   evidence_span=ev, rationale=rationale))
    t["explain"] = (time.perf_counter() - t0) * 1000

    t0 = time.perf_counter()
    if use_llm_summary is None:
        use_llm_summary = bool(s.openrouter_api_key)
    summary = summarise(profile, results, client=client, settings=s, use_llm=use_llm_summary)
    t["summarise"] = (time.perf_counter() - t0) * 1000

    if any(r.job.primary.source == "linkedin_dataset" for r in results):
        notices.append("Some results come from the offline dataset snapshot and may no longer be open.")
    return MatchResponse(profile=profile, results=results, summary=summary, linkedin_search_links=links,
                         abstain=None, notices=notices, timings_ms={k: round(v, 1) for k, v in t.items()},
                         index=index_info)


# ---------------------------------------------------------------- app
app = FastAPI(title="JobMatch RAG", version="1.0")
app.add_middleware(CORSMiddleware, allow_origins=get_settings().cors_list, allow_methods=["*"], allow_headers=["*"])


def _err(status: int, error: str, message: str, fix: str = "", **extra) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": error, "message": message, "fix": fix, **extra})


@app.exception_handler(ConfigError)
async def _config_error(_: Request, e: ConfigError):
    return _err(500, "config_error", str(e), "Fix rag/.env and restart the API.")


@app.exception_handler(UpstreamModelError)
async def _model_error(_: Request, e: UpstreamModelError):
    return _err(502, "upstream_model_error", str(e), "Check the model slug in rag/.env or try again in a minute.",
                model=e.model)


@app.exception_handler(UpstreamSourceError)
async def _source_error(_: Request, e: UpstreamSourceError):
    return _err(502, "upstream_source_error", str(e), "The job source is down or out of quota.", source=e.source)


@app.exception_handler(IndexMismatch)
async def _index_error(_: Request, e: IndexMismatch):
    return _err(409, "index_mismatch", str(e), "Run: python scripts/build_index.py --reset")


@app.exception_handler(NotAJD)
async def _not_jd(_: Request, e: NotAJD):
    return _err(422, "not_a_jd", str(e), "Paste a full job description (title, responsibilities, requirements).",
                code=e.code)


@app.post("/jd/parse", response_model=ParseResponse)
async def jd_parse(request: Request):
    ctype = request.headers.get("content-type", "")
    data, filename, text = None, None, None
    if ctype.startswith("multipart/form-data"):
        form = await request.form()
        f = form.get("file")
        if f is not None and hasattr(f, "read"):
            data, filename = await f.read(), f.filename
            if len(data) > 10 * 1024 * 1024:
                raise NotAJD("unsupported", "File is larger than 10 MB.")
        text = form.get("text") if isinstance(form.get("text"), str) else None
    else:
        body = await request.json()
        text = body.get("text")
    raw, ocr_used, warnings = extract_text(data, filename, text)
    profile, w2 = profile_from_text(raw)
    return ParseResponse(profile=profile, source_text_chars=len(raw), ocr_used=ocr_used, warnings=warnings + w2)


@app.post("/match", response_model=MatchResponse)
def match(req: MatchRequest):
    return match_jobs(req)


@app.get("/jobs/{job_uid}", response_model=JobPosting)
def job(job_uid: str):
    if not job_uid.isalnum():
        raise HTTPException(400, "invalid job id")
    j = get_store().load_artefact(job_uid)
    if not j:
        raise HTTPException(404, "job not found")
    return j


@app.get("/")
def root():
    return {"service": "JobMatch RAG API", "ui": "http://127.0.0.1:3000", "docs": "/docs", "health": "/health"}


@app.get("/health")
def health():
    return health_report()


@app.get("/examples")
def examples():
    d = Path(get_settings().resources_dir) / "example_jds"
    out = []
    for p in sorted(d.glob("*.txt")):
        txt = p.read_text(encoding="utf-8")
        out.append({"id": p.stem, "title": txt.splitlines()[0].strip(), "text": txt})
    return out


_refresh_lock = threading.Lock()


@app.post("/admin/refresh")
def admin_refresh(background: BackgroundTasks, x_admin_token: str = Header(default="")):
    s = get_settings()
    if not x_admin_token or x_admin_token != s.admin_token or s.admin_token == "change-me":
        raise HTTPException(403, "admin token missing, wrong, or still the default 'change-me'")
    if _refresh_lock.locked():
        return {"started": False, "reason": "a refresh is already running"}

    def run():
        with _refresh_lock:
            from .pipeline import build_index
            build_index(reset=False, log=lambda *_: None)
            from .store import get_store as gs
            gs(fresh=True)

    background.add_task(run)
    return {"started": True}
