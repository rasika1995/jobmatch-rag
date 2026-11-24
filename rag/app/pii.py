"""Strip personal data from user input before any model call."""
from __future__ import annotations

import re

EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE = re.compile(r"(?<!\w)(?:\+?\d{1,3}[\s.-]?)?(?:\(?\d{2,4}\)?[\s.-]?){2,4}\d{3,4}(?!\w)")
URL = re.compile(r"https?://\S+|www\.\S+")
YEAR_RANGE = re.compile(r"^(19|20)\d{2}\s*[-–]\s*(19|20)\d{2}$")


def strip_pii(text: str, keep_domains: tuple[str, ...] = ()) -> tuple[str, dict]:
    counts = {"emails": 0, "phones": 0, "urls": 0}

    def _email(m):
        counts["emails"] += 1
        return "[email removed]"

    def _phone(m):
        s = m.group(0)
        digits = re.sub(r"\D", "", s)
        if len(digits) < 8 or YEAR_RANGE.match(s.strip()):   # years, "5+ years", salary-like short numbers
            return s
        counts["phones"] += 1
        return "[phone removed]"

    def _url(m):
        u = m.group(0)
        if any(d in u for d in keep_domains):
            return u
        counts["urls"] += 1
        return "[link removed]"

    text = EMAIL.sub(_email, text or "")
    text = URL.sub(_url, text)
    text = PHONE.sub(_phone, text)
    return text, counts
