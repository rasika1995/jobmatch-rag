"""Enrichment: sections, canonical skills (dictionary first, batched+cached LLM second, grounded),
responsibilities summary and the compact `search_text`. The original description is never modified."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from .config import Settings, get_settings
from .schemas import JobPosting
from .skills import PostingExtraction, get_dictionary, llm_extract_batch

NICE_HDR = re.compile(r"^\s*[#*\-•]*\s*(nice[- ]to[- ]haves?|preferred( qualifications| skills)?|bonus( points)?|"
                      r"pluses|desirable|it would be great if|good to have)\b.*$", re.I | re.M)
REQ_HDR = re.compile(r"^\s*[#*\-•]*\s*(requirements|qualifications|what you('ll)? (need|bring)|must[- ]haves?|"
                     r"who you are|what we('re| are) looking for|skills|experience|required)\b.*$", re.I | re.M)
RESP_HDR = re.compile(r"^\s*[#*\-•]*\s*(responsibilities|what you('ll| will) do|the role|your role|duties|"
                      r"key responsibilities|day to day|in this role)\b.*$", re.I | re.M)
ANY_HDR = re.compile(r"^\s*[#*]*\s*[A-Z][A-Za-z' /&-]{2,45}:?\s*$", re.M)
BOILERPLATE = re.compile(r"(equal opportunity|eeo|without regard to|race, colou?r|veteran status|reasonable accommodation|"
                         r"benefits include|we offer|perks|401\(k\)|paid time off|health insurance|about us|who we are|"
                         r"privacy notice|e-verify)", re.I)


def strip_boilerplate(text: str) -> str:
    paras = re.split(r"\n\s*\n", text or "")
    keep = [p for p in paras if len(BOILERPLATE.findall(p)) < 2 and not re.match(r"(?i)\s*(about us|who we are|benefits|perks)\b", p)]
    return "\n\n".join(keep) if keep else (text or "")


def section(text: str, header: re.Pattern) -> str:
    m = header.search(text or "")
    if not m:
        return ""
    rest = text[m.end():]
    nxt = None
    for h in (NICE_HDR, REQ_HDR, RESP_HDR, ANY_HDR):
        mm = h.search(rest)
        if mm and mm.start() > 0 and (nxt is None or mm.start() < nxt):
            nxt = mm.start()
    body = rest[:nxt] if nxt else rest
    inline = text[m.start():m.end()]
    tail = inline.split(":", 1)[1] if ":" in inline else ""   # "Nice to have: Tailwind, Storybook"
    return (tail + "\n" + body).strip()[:3000]


def split_skills(text: str, skills: list[str]) -> tuple[list[str], list[str]]:
    """Skills only mentioned in a nice-to-have section are 'nice'; everything else is must-have."""
    d = get_dictionary()
    nice_text = section(text, NICE_HDR)
    nice_set = set(d.find(nice_text)) if nice_text else set()
    if not nice_set:
        return skills, []
    body_wo_nice = (text or "").replace(nice_text, " ")
    must_set = set(d.find(body_wo_nice))
    must = [s for s in skills if s not in nice_set or s in must_set]
    nice = [s for s in skills if s in nice_set and s not in must_set]
    return must, nice


def deterministic_summary(text: str, limit: int = 60) -> str:
    resp = section(text, RESP_HDR) or strip_boilerplate(text)
    lines = [re.sub(r"^[\s\-*•·0-9.)]+", "", l).strip() for l in resp.splitlines()]
    lines = [l for l in lines if len(l) > 15]
    words = " ".join(lines[:4]).split()
    return " ".join(words[:limit])


def build_search_text(title_canonical: str, seniority: str, must: list[str], nice: list[str], summary: str,
                      job_family: str | None = None) -> str:
    """Shared template for postings AND query profiles (query/document symmetry)."""
    parts = [f"{seniority if seniority != 'unknown' else ''} {title_canonical}".strip()]
    if job_family:
        parts.append(f"family: {job_family}")
    if must:
        parts.append("skills: " + ", ".join(must[:25]))
    if nice:
        parts.append("nice to have: " + ", ".join(nice[:10]))
    if summary:
        parts.append(summary)
    return " | ".join(parts)[:1500]


def _cache_path(s: Settings, desc: str) -> Path:
    return Path(s.data_dir) / "cache" / "llm" / f"extract_{hashlib.sha256(desc.encode()).hexdigest()}.json"


def enrich_postings(postings: list[JobPosting], client=None, use_llm: bool = True, batch_size: int = 15,
                    seeds: dict[str, list[str]] | None = None, settings: Settings | None = None) -> dict:
    """Mutates postings in place. Returns stats for the index report."""
    s = settings or get_settings()
    d = get_dictionary()
    stats = {"postings": len(postings), "llm_calls": 0, "llm_cached": 0, "llm_needed": 0,
             "dropped_ungrounded": 0, "unknown_skills": {}}
    need_llm: list[JobPosting] = []
    for p in postings:
        text = p.description_original
        found = d.find(text)
        seed_known, _ = d.canonicalise((seeds or {}).get(p.job_uid, []))
        for k in seed_known:
            if k not in found and d.grounded(k, text):
                found.append(k)
        p.skills, p.skills_nice = split_skills(text, found)
        p.responsibilities_summary = deterministic_summary(text)
        if len(found) < 3:
            need_llm.append(p)

    stats["llm_needed"] = len(need_llm)
    if use_llm and need_llm:
        if client is None:
            from .openrouter import get_client
            client = get_client()
        todo: list[JobPosting] = []
        cached: dict[str, PostingExtraction] = {}
        for p in need_llm:
            cp = _cache_path(s, p.description_original)
            if cp.exists():
                cached[p.job_uid] = PostingExtraction.model_validate_json(cp.read_text())
                stats["llm_cached"] += 1
            else:
                todo.append(p)
        for i in range(0, len(todo), batch_size):
            batch = todo[i:i + batch_size]
            res = llm_extract_batch(client, [(p.job_uid, p.title_original, p.description_original) for p in batch],
                                    s.extract_model)
            stats["llm_calls"] += 1
            for p in batch:
                ext = res.get(p.job_uid) or PostingExtraction(id=p.job_uid)
                cp = _cache_path(s, p.description_original)
                cp.parent.mkdir(parents=True, exist_ok=True)
                cp.write_text(ext.model_dump_json())
                cached[p.job_uid] = ext
        for p in need_llm:
            ext = cached.get(p.job_uid)
            if not ext:
                continue
            text = p.description_original
            for field, target in (("must_have", p.skills), ("nice_to_have", p.skills_nice)):
                known, unknown = d.canonicalise(getattr(ext, field))
                for k in known:
                    if k in p.skills or k in p.skills_nice:
                        continue
                    if d.grounded(k, text):
                        target.append(k)
                    else:
                        stats["dropped_ungrounded"] += 1
                for u in unknown:   # keep literal-in-text unknown skills, flagged for dictionary growth
                    if re.search(rf"(?<![A-Za-z0-9]){re.escape(u)}(?![A-Za-z0-9])", text, re.I):
                        if u not in target:
                            target.append(u)
                        stats["unknown_skills"][u] = stats["unknown_skills"].get(u, 0) + 1
                    else:
                        stats["dropped_ungrounded"] += 1
            if ext.years_experience and not p.years_experience:
                p.years_experience = ext.years_experience
            if ext.responsibilities_summary:
                p.responsibilities_summary = " ".join(ext.responsibilities_summary.split()[:60])

    for p in postings:
        p.search_text = build_search_text(p.title_canonical, p.seniority, p.skills, p.skills_nice,
                                          p.responsibilities_summary, p.job_family)
    with_3 = sum(1 for p in postings if len(p.skills) + len(p.skills_nice) >= 3)
    stats["pct_with_3_skills"] = round(100 * with_3 / max(1, len(postings)), 1)
    stats["mean_skills"] = round(sum(len(p.skills) + len(p.skills_nice) for p in postings) / max(1, len(postings)), 2)
    stats["unknown_skills"] = dict(sorted(stats["unknown_skills"].items(), key=lambda kv: -kv[1])[:50])
    return stats


def ensure_original_unchanged(before: dict[str, str], postings: list[JobPosting]) -> None:
    for p in postings:
        if before.get(p.job_uid) is not None and before[p.job_uid] != p.description_original:
            raise AssertionError(f"description_original modified for {p.job_uid}")


def dump_unknown(stats: dict) -> str:
    return json.dumps(stats.get("unknown_skills", {}), indent=1)
