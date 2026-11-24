"""Why each job matched: deterministic matched/missing skills and a verbatim evidence span;
optional one-line LLM rationale that sees ONLY the profile and the evidence span."""
from __future__ import annotations

import re

from pydantic import BaseModel

from .config import Settings, get_settings
from .schemas import JDProfile, JobPosting
from .skills import get_dictionary


def matched_and_missing(profile: JDProfile, job: JobPosting) -> tuple[list[str], list[str]]:
    have = {s.lower() for s in job.skills + job.skills_nice}
    wanted = profile.must_have_skills + [s for s in profile.nice_to_have_skills if s not in profile.must_have_skills]
    matched = [s for s in wanted if s.lower() in have]
    missing = [s for s in profile.must_have_skills if s.lower() not in have]
    return matched, missing


def evidence_span(job: JobPosting, matched: list[str], max_len: int = 320) -> str:
    """The sentence/line of the ORIGINAL description containing the most matched skills (verbatim)."""
    text = job.description_original
    units = [u.strip() for u in re.split(r"(?<=[.!?])\s+|\n+", text) if len(u.strip()) > 20]
    if not units:
        return text[:max_len]
    d = get_dictionary()
    want = {m.lower() for m in matched}
    best, best_score = units[0], -1
    for u in units:
        score = sum(1 for s in d.find(u) if s.lower() in want)
        if score > best_score:
            best, best_score = u, score
    if len(best) > max_len:
        best = best[:max_len].rsplit(" ", 1)[0] + "…"
    return best


class Rationale(BaseModel):
    rationale: str


RATIONALE_SYSTEM = ("Write ONE sentence (<= 25 words) explaining why this job matches the target role. Use ONLY the "
                    "facts provided; do not mention any skill, company or requirement that is not in them. "
                    "Return JSON {\"rationale\": str}.")


def llm_rationale(profile: JDProfile, job: JobPosting, matched: list[str], missing: list[str], evidence: str,
                  client, settings: Settings | None = None) -> str | None:
    s = settings or get_settings()
    facts = (f"Target role: {profile.title} ({profile.seniority})\nJob: {job.title_original} at {job.company}\n"
             f"Matched skills: {', '.join(matched) or 'none'}\nMissing must-haves: {', '.join(missing) or 'none'}\n"
             f"Evidence from posting: \"{evidence}\"")
    try:
        r: Rationale = client.chat_json(s.explain_model, RATIONALE_SYSTEM, facts, schema=Rationale, max_tokens=120,
                                        purpose="explain")
    except Exception:  # noqa: BLE001 - rationale is optional; never fail the match for it
        return None
    d = get_dictionary()
    allowed = {x.lower() for x in matched + missing}
    if any(sk.lower() not in allowed for sk in d.find(r.rationale)):
        return None   # mentions a skill not in the facts: drop it rather than show an ungrounded claim
    return r.rationale.strip()
