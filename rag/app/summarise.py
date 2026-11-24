"""The "G" in RAG: a grounded summary of the top-k results.

1. Build a FACTS PACK in code (numbered results + aggregates computed in code, never by the LLM).
2. Ask the LLM for <= 120 words that cite results as [n], using only the facts.
3. VALIDATE: citations exist; every number matches a fact; every skill named is in the facts (and in the
   cited results' facts for that sentence); no capitalised name that is absent from the facts.
4. Retry once with the validation errors; then fall back to a deterministic template.
Never called when the match abstains.
"""
from __future__ import annotations

import hashlib
import json
import re
from collections import Counter

from pydantic import BaseModel, Field

from .config import Settings, get_settings
from .schemas import GroundedSummary, JDProfile, MatchResult
from .skills import get_dictionary

MAX_WORDS = 120

# Capitalised words that may appear in a summary without being in the facts.
COMMON = set("""a an and are as at be but by for from has have if in is it its of on or so that the their there these this
those to was were will with you your yours most many several some all both each few top best strongest strong good weak
fits fit roles role jobs job matches match results result openings opening positions position among across also
however overall about around nearly almost only just which while where who whose what when here note notably commonly
frequently often typically usually require requires required requirement requirements ask asks expect expects want wants
skill skills gap gaps missing lack lacks consider apply applying focus none no one two three four five six seven eight nine
ten remote hybrid onsite on-site in-office office based located location locations senior junior mid lead principal
staff manager director intern level levels seniority full-time part-time contract experience years year the""".split())

WORD_NUM = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
            "eleven": 11, "twelve": 12}


class LLMSummary(BaseModel):
    text: str
    citations: list[int] = Field(default_factory=list)
    claims: list[dict] = Field(default_factory=list)


SUMMARY_SYSTEM = (
    "You write a short summary for a job seeker about the job matches below. Using ONLY the facts provided, say how many "
    "matches there are and where (work mode / locations), the requirements they commonly share, the skills the seeker "
    "most often lacks, and the 2-3 strongest fits. Cite result numbers like [1] or [2][5] after each claim about specific "
    "results. Do NOT mention any company, skill, number or location that is not in the facts. Use digits for numbers and "
    "copy counts exactly from the aggregates. If the results are weak, say so plainly. Maximum 120 words. "
    "Return JSON: {\"text\": str, \"citations\": [int], \"claims\": [{\"sentence\": str, \"cited\": [int]}]}"
)


# ---------------------------------------------------------------- facts pack
def build_facts(profile: JDProfile, results: list[MatchResult], top_k: int) -> dict:
    rs = results[:top_k]
    items = []
    for r in rs:
        j = r.job
        items.append({"n": r.rank, "title": j.title_original, "company": j.company, "location": j.location.label(),
                      "country": j.location.country_code, "work_mode": j.work_mode, "seniority": j.seniority,
                      "label": r.label, "matched": r.matched_skills, "missing": r.missing_must_haves,
                      "skills": (j.skills + j.skills_nice)[:20], "evidence": r.evidence_span})
    req = Counter(s for it in items for s in it["skills"])
    gaps = Counter(s for it in items for s in it["missing"])
    agg = {
        "total_results": len(results), "summarised_results": len(items),
        "by_work_mode": dict(Counter(it["work_mode"] for it in items)),
        "by_country": dict(Counter(it["country"] or "unknown" for it in items)),
        "by_label": dict(Counter(it["label"] for it in items)),
        "top_required_skills": [[k, v] for k, v in req.most_common(6)],
        "top_missing_must_haves": [[k, v] for k, v in gaps.most_common(5)],
    }
    return {"target": {"title": profile.title, "seniority": profile.seniority,
                       "must_have": profile.must_have_skills, "location": profile.location.label() if profile.location else None,
                       "work_mode": profile.work_mode},
            "results": items, "aggregates": agg}


def facts_hash(facts: dict) -> str:
    return hashlib.sha256(json.dumps(facts, sort_keys=True).encode()).hexdigest()[:16]


def _facts_text(facts: dict) -> str:
    return json.dumps(facts, ensure_ascii=False).lower()


def _allowed_numbers(facts: dict) -> set[int]:
    nums: set[int] = set(range(0, len(facts["results"]) + 1))
    agg = facts["aggregates"]
    nums |= {agg["total_results"], agg["summarised_results"]}
    for d in (agg["by_work_mode"], agg["by_country"], agg["by_label"]):
        nums |= set(d.values())
    for _, v in agg["top_required_skills"] + agg["top_missing_must_haves"]:
        nums.add(v)
    nums |= {len(it["matched"]) for it in facts["results"]} | {len(it["missing"]) for it in facts["results"]}
    blob = json.dumps(facts)
    nums |= {int(x) for x in re.findall(r"\b\d{1,4}\b", blob)}   # e.g. "5+ years" in titles/evidence
    return nums


# ---------------------------------------------------------------- validator
def validate_summary(text: str, facts: dict) -> list[str]:
    errors: list[str] = []
    n_results = len(facts["results"])
    by_n = {it["n"]: it for it in facts["results"]}
    ftext = _facts_text(facts)
    d = get_dictionary()

    if len(text.split()) > MAX_WORDS + 10:
        errors.append(f"too long ({len(text.split())} words > {MAX_WORDS})")

    cites = [int(c) for c in re.findall(r"\[(\d+)\]", text)]
    for c in cites:
        if c not in by_n:
            errors.append(f"citation [{c}] does not refer to a shown result (1..{n_results})")

    body = re.sub(r"\[\d+\]", " ", text)
    allowed = _allowed_numbers(facts)
    for m in re.finditer(r"(?<![\w.])(\d+(?:\.\d+)?)%?(?![\w.])", body):
        v = float(m.group(1))
        if v != int(v) or int(v) not in allowed:
            errors.append(f"number {m.group(0)} is not in the facts")
    for w, v in WORD_NUM.items():
        if re.search(rf"\b{w}\b", body, re.I) and v not in allowed:
            errors.append(f"number '{w}' is not in the facts")

    fact_skills = {s.lower() for it in facts["results"] for s in it["skills"] + it["missing"] + it["matched"]}
    fact_skills |= {s.lower() for s in facts["target"]["must_have"]}
    for sk in d.find(body):
        if sk.lower() not in fact_skills:
            errors.append(f"skill '{sk}' is not in the facts")

    # per-sentence citation support: skills/companies in a cited sentence must belong to a cited result
    for sent in re.split(r"(?<=[.!?])\s+", text):
        sc = [int(c) for c in re.findall(r"\[(\d+)\]", sent) if int(c) in by_n]
        if not sc:
            continue
        cited_skills = {s.lower() for c in sc for s in by_n[c]["skills"] + by_n[c]["missing"] + by_n[c]["matched"]}
        cited_skills |= {s.lower() for s in facts["target"]["must_have"]}
        for sk in d.find(re.sub(r"\[\d+\]", " ", sent)):
            if sk.lower() in fact_skills and sk.lower() not in cited_skills:
                errors.append(f"'{sk}' is cited to {sc} but those results do not mention it")
        for it in facts["results"]:
            if it["company"] and re.search(rf"(?<!\w){re.escape(it['company'])}(?!\w)", sent) and it["n"] not in sc:
                if not any(by_n[c]["company"] == it["company"] for c in sc):
                    errors.append(f"company '{it['company']}' is cited to {sc} but is result [{it['n']}]")

    # unknown capitalised names (companies, places, products) not present anywhere in the facts
    for sent in re.split(r"(?<=[.!?:;])\s+", body):
        words = re.findall(r"[A-Za-z][A-Za-z0-9&'.+#-]*", sent)
        for i, w in enumerate(words):
            wc = w.strip(".'")
            if not wc or not wc[0].isupper() or i == 0:
                continue
            if wc.lower() in COMMON or wc.lower() in ftext or wc.lower().rstrip("s") in ftext:
                continue
            if d.find(wc):
                continue   # skills are checked above
            errors.append(f"name '{wc}' is not in the facts")
    return sorted(set(errors))


# ---------------------------------------------------------------- template fallback
def template_summary(facts: dict) -> str:
    agg = facts["aggregates"]
    parts = [f"{agg['total_results']} matches"]
    modes = " · ".join(f"{v} {k}" for k, v in sorted(agg["by_work_mode"].items(), key=lambda kv: -kv[1]) if k != "unknown")
    if modes:
        parts.append(modes)
    if agg["top_required_skills"]:
        parts.append("top skills: " + ", ".join(f"{k} ({v})" for k, v in agg["top_required_skills"][:4]))
    if agg["top_missing_must_haves"]:
        parts.append("most common gap: " + ", ".join(f"{k} ({v})" for k, v in agg["top_missing_must_haves"][:2]))
    strong = [it["n"] for it in facts["results"] if it["label"] == "strong"][:3]
    if strong:
        parts.append("strongest fits: " + " ".join(f"[{n}]" for n in strong))
    elif facts["results"] and all(it["label"] == "weak" for it in facts["results"]):
        parts.append("all matches are weak")
    return " · ".join(parts)


def summarise(profile: JDProfile, results: list[MatchResult], *, client=None, settings: Settings | None = None,
              use_llm: bool = True) -> GroundedSummary | None:
    s = settings or get_settings()
    if not results:
        return None
    facts = build_facts(profile, results, s.summary_top_k)
    fh = facts_hash(facts)
    template = GroundedSummary(text=template_summary(facts), citations=[int(c) for c in re.findall(r"\[(\d+)\]", template_summary(facts))],
                               mode="template", validated=True, model=None, facts_pack_hash=fh)
    if not (use_llm and s.summary_enabled):
        return template
    if client is None:
        from .openrouter import get_client
        client = get_client()
    user = "FACTS:\n" + json.dumps(facts, ensure_ascii=False, indent=1)
    errors: list[str] = []
    for attempt in range(2):
        prompt = user if attempt == 0 else (user + "\n\nYour previous summary failed validation: " + "; ".join(errors)
                                             + ". Fix these problems and use ONLY the facts.")
        try:
            out: LLMSummary = client.chat_json(s.summary_model, SUMMARY_SYSTEM, prompt, schema=LLMSummary,
                                               max_tokens=600, purpose="summary")
        except Exception as e:  # noqa: BLE001 - summary failure must never fail the match
            errors = [f"model error: {e}"]
            break
        errors = validate_summary(out.text, facts)
        if not errors:
            return GroundedSummary(text=out.text.strip(), citations=sorted({int(c) for c in re.findall(r"\[(\d+)\]", out.text)}),
                                   claims=out.claims, mode="generated", validated=True, model=s.summary_model,
                                   facts_pack_hash=fh)
    template.claims = [{"validation_errors": errors}]
    return template
