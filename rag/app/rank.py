"""Deterministic feature rerank (+ optional LLM rerank), company cap, labels and thresholds."""
from __future__ import annotations

from pydantic import BaseModel, Field

from .config import Settings, get_settings
from .schemas import SENIORITY_ORDER, JDProfile

W_FUSED, W_COVERAGE, W_SENIORITY = 0.6, 0.3, 0.1
STRONG = 0.70


def coverage(profile: JDProfile, skills: list[str]) -> float:
    must = [s.lower() for s in profile.must_have_skills]
    if not must:
        return 0.0
    have = {s.lower() for s in skills or []}
    return sum(1 for m in must if m in have) / len(must)


def seniority_match(a: str, b: str) -> float:
    if a == b and a != "unknown":
        return 1.0
    if "unknown" in (a, b) or a not in SENIORITY_ORDER or b not in SENIORITY_ORDER:
        return 0.5
    return 0.5 if abs(SENIORITY_ORDER.index(a) - SENIORITY_ORDER.index(b)) == 1 else 0.0


MIN_COVERAGE_GOOD, MIN_COVERAGE_STRONG = 0.3, 0.6


def label_for(score: float, min_score: float, cov: float | None = None) -> str:
    """Rank fusion is relative (the top hit always scores high), so labels are also gated on must-have
    coverage, an absolute signal: 'good' needs >= 30% of must-haves, 'strong' >= 60%.
    cov=None means the profile has no must-haves (gate skipped)."""
    if score >= STRONG and (cov is None or cov >= MIN_COVERAGE_STRONG):
        return "strong"
    if score >= min_score and (cov is None or cov >= MIN_COVERAGE_GOOD):
        return "good"
    return "weak"


def feature_rerank(profile: JDProfile, cands: list[dict], settings: Settings | None = None) -> list[dict]:
    s = settings or get_settings()
    for c in cands:
        pl = c["payload"]
        cov = coverage(profile, pl.get("skills") or [])
        sen = seniority_match(profile.seniority, pl.get("seniority", "unknown"))
        c["coverage"], c["seniority"] = cov, sen
        c["score"] = W_FUSED * c["fused"] + W_COVERAGE * cov + W_SENIORITY * sen
        c["label"] = label_for(c["score"], s.min_match_score, cov if profile.must_have_skills else None)
    return sorted(cands, key=lambda c: -c["score"])


def cap_per_company(cands: list[dict], per_company: int) -> list[dict]:
    seen: dict[str, int] = {}
    out = []
    for c in cands:
        key = (c["payload"].get("company") or "").lower()
        seen[key] = seen.get(key, 0) + 1
        if seen[key] <= per_company:
            out.append(c)
    return out


class LLMRerankItem(BaseModel):
    n: int
    score: int = Field(ge=0, le=10)


class LLMRerank(BaseModel):
    items: list[LLMRerankItem]


RERANK_SYSTEM = ("You judge how well each job posting matches a job-seeker's target role profile. Consider role family, "
                 "seniority, must-have skills and location/work mode. Score 0-10 (10 = same role, compatible seniority, "
                 "most must-haves). Return JSON {\"items\": [{\"n\": int, \"score\": int}]} for every n.")


def llm_rerank(profile: JDProfile, cands: list[dict], client, settings: Settings | None = None, top: int = 30) -> list[dict]:
    s = settings or get_settings()
    head, tail = cands[:top], cands[top:]
    lines = [f"[{i}] {c['payload'].get('title_original')} | {c['payload'].get('company')} | "
             f"{c['payload'].get('seniority')} | {c['payload'].get('work_mode')} | {c['payload'].get('country_code')} | "
             f"skills: {', '.join((c['payload'].get('skills') or [])[:15])}" for i, c in enumerate(head, 1)]
    prof = (f"Target: {profile.title} ({profile.seniority}); must: {', '.join(profile.must_have_skills)}; "
            f"nice: {', '.join(profile.nice_to_have_skills)}; location: {profile.location.label() if profile.location else 'any'}; "
            f"work mode: {profile.work_mode}")
    res: LLMRerank = client.chat_json(s.rerank_model, RERANK_SYSTEM, prof + "\n\nPostings:\n" + "\n".join(lines),
                                      schema=LLMRerank, max_tokens=60 * len(head) + 100, purpose="rerank")
    by_n = {it.n: it.score for it in res.items}
    for i, c in enumerate(head, 1):
        llm = by_n.get(i)
        if llm is not None:
            c["llm_rerank"] = llm / 10
            c["score"] = 0.5 * c["score"] + 0.5 * c["llm_rerank"]
            c["label"] = label_for(c["score"], s.min_match_score, c["coverage"] if profile.must_have_skills else None)
    return sorted(head, key=lambda c: -c["score"]) + tail
