"""Skill dictionary + canonicalisation + grounded LLM extraction.

The SAME dictionary is applied to postings and to the input JD, so both sides share one vocabulary."""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

from pydantic import BaseModel, Field

from .config import get_settings

# Surface forms that are also ordinary English words/letters ("go", "excel at", "rust", "node").
# They only match when capitalised or upper-case ("Go", "GO", "Excel", "JS"), never all-lowercase.
AMBIGUOUS = {"go", "r", "swift", "rust", "dart", "julia", "ruby", "perl", "excel", "spark", "hive", "helm",
             "beam", "flask", "sketch", "looker", "ts", "js", "ae", "po", "pm", "ux", "ml", "s3", "lambda",
             "node", "elt", "ppc", "ehr", "emr", "sre", "tax", "rails", "mongo", "vue", "express"}


class SkillDictionary:
    def __init__(self, aliases: dict[str, list[str]], stoplist: set[str]):
        self.canon: dict[str, str] = {}          # lowercased surface form -> canonical
        self.patterns: list[tuple[re.Pattern, str]] = []
        self.stoplist = stoplist
        for canon, alist in aliases.items():
            self.canon[canon.lower()] = canon
            for a in alist:
                self.canon[a.lower()] = canon
            for form in [canon, *alist]:
                if form.lower() in AMBIGUOUS:
                    variants = {form, form.upper(), form[:1].upper() + form[1:]} - {form.lower()}
                    if form != form.lower():
                        variants.add(form)
                    pat, flags = "|".join(re.escape(v) for v in sorted(variants)), 0
                else:
                    pat, flags = re.escape(form), re.I
                # word boundaries that tolerate symbols like C++, C#, .NET, Node.js
                self.patterns.append((re.compile(rf"(?<![A-Za-z0-9])(?:{pat})(?![A-Za-z0-9+#&])", flags), canon))
        # longest forms first so "React Native" wins over "React"
        self.patterns.sort(key=lambda p: -len(p[0].pattern))

    @property
    def size(self) -> int:
        return len({c for c in self.canon.values()})

    def find(self, text: str) -> list[str]:
        """Skills mentioned in text, canonical, in first-mention order, de-duplicated."""
        found: list[tuple[int, str]] = []
        spans: list[tuple[int, int]] = []
        for pat, canon in self.patterns:
            for m in pat.finditer(text or ""):
                s, e = m.span()
                if any(s < b and e > a for a, b in spans):   # overlaps a longer match
                    continue
                spans.append((s, e))
                found.append((s, canon))
        seen, out = set(), []
        for _, c in sorted(found):
            if c not in seen:
                seen.add(c)
                out.append(c)
        return out

    def canonicalise(self, skills: list[str]) -> tuple[list[str], list[str]]:
        """-> (known canonical skills, unknown skills kept as given). Drops soft skills."""
        known, unknown, seen = [], [], set()
        for s in skills:
            s2 = re.sub(r"\s+", " ", str(s)).strip().strip(".,;:")
            if not s2 or s2.lower() in self.stoplist or len(s2) > 40:
                continue
            c = self.canon.get(s2.lower())
            if c:
                if c not in seen:
                    seen.add(c)
                    known.append(c)
            else:
                hits = self.find(s2)
                if len(hits) == 1 and len(s2) <= len(hits[0]) + 12:
                    if hits[0] not in seen:
                        seen.add(hits[0])
                        known.append(hits[0])
                elif s2.lower() not in seen:
                    seen.add(s2.lower())
                    unknown.append(s2)
        return known, unknown

    def grounded(self, skill: str, text: str) -> bool:
        """Is the (canonical) skill actually supported by the text (itself or an alias)?"""
        canon = self.canon.get(skill.lower(), skill)
        if canon in self.find(text):
            return True
        return re.search(rf"(?<![A-Za-z0-9]){re.escape(skill)}(?![A-Za-z0-9])", text or "", re.I) is not None


@lru_cache
def _load(resources_dir: str) -> SkillDictionary:
    d = Path(resources_dir)
    aliases = json.loads((d / "skills_aliases.json").read_text())
    stop = {l.strip().lower() for l in (d / "soft_skill_stoplist.txt").read_text().splitlines() if l.strip()}
    return SkillDictionary(aliases, stop)


def get_dictionary() -> SkillDictionary:
    return _load(str(get_settings().resources_dir))


# ---------------------------------------------------------------- LLM extraction (batched)
class PostingExtraction(BaseModel):
    id: str
    must_have: list[str] = Field(default_factory=list)
    nice_to_have: list[str] = Field(default_factory=list)
    years_experience: int | None = None
    responsibilities_summary: str = ""


class BatchExtraction(BaseModel):
    items: list[PostingExtraction]


EXTRACT_SYSTEM = (
    "You extract structured requirements from job postings. Use ONLY information present in each posting. "
    "Skills are concrete, named skills, tools, languages, platforms or domain competencies (e.g. 'Python', "
    "'Kubernetes', 'Financial Modeling', 'SEO'). Never include soft skills like communication or teamwork. "
    "Return JSON: {\"items\": [{\"id\": str, \"must_have\": [str], \"nice_to_have\": [str], "
    "\"years_experience\": int|null, \"responsibilities_summary\": str (<= 60 words)}]}. One item per posting, same ids."
)


def llm_extract_batch(client, postings: list[tuple[str, str, str]], model: str) -> dict[str, PostingExtraction]:
    """postings: [(id, title, description)] -> {id: extraction}. Descriptions are clipped to keep prompts small."""
    blocks = [f"### id: {pid}\nTitle: {title}\n{desc[:3500]}" for pid, title, desc in postings]
    res = client.chat_json(model, EXTRACT_SYSTEM, "\n\n".join(blocks), schema=BatchExtraction,
                           max_tokens=400 * len(postings) + 200, purpose="extract_postings")
    return {it.id: it for it in res.items}
