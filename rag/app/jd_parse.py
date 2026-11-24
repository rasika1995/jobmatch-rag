"""Input JD -> text (paste / PDF / DOCX / image, with vision OCR fallback) -> validated JDProfile, or a refusal."""
from __future__ import annotations

import io
import re

from pydantic import BaseModel, Field

from .config import Settings, get_settings
from .enrich import split_skills, strip_boilerplate
from .normalise import canonical_title, parse_location, seniority_of, work_mode_of, years_of
from .pii import strip_pii
from .schemas import JDProfile, Location
from .skills import get_dictionary

OCR_PROMPT = ("Transcribe all text in this image exactly, preserving headings and bullet points. "
              "Output only the text.")
MAX_SIDE = 1600


class NotAJD(ValueError):
    """Input refused. `code` is one of: empty, too_short, unreadable, not_a_jd, unsupported."""

    def __init__(self, code: str, reason: str):
        self.code = code
        super().__init__(reason)


# ---------------------------------------------------------------- file -> text
def _downscale_png(img_bytes: bytes) -> bytes:
    from PIL import Image
    im = Image.open(io.BytesIO(img_bytes))
    im = im.convert("RGB")
    w, h = im.size
    if max(w, h) > MAX_SIDE:
        r = MAX_SIDE / max(w, h)
        im = im.resize((int(w * r), int(h * r)))
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    return buf.getvalue()


def extract_text(data: bytes | None = None, filename: str | None = None, text: str | None = None,
                 client=None) -> tuple[str, bool, list[str]]:
    """-> (text, ocr_used, warnings)."""
    warnings: list[str] = []
    if text is not None and not data:
        return text, False, warnings
    if not data:
        raise NotAJD("empty", "No text or file was provided.")
    name = (filename or "").lower()

    def _ocr(png: bytes) -> str:
        nonlocal client
        if client is None:
            from .openrouter import get_client
            client = get_client()
        return client.vision_text(_downscale_png(png), OCR_PROMPT)

    if name.endswith(".pdf") or data[:4] == b"%PDF":
        import pymupdf as fitz
        doc = fitz.open(stream=data, filetype="pdf")
        parts, ocr = [], False
        for page in doc:
            t = page.get_text("text")
            if len(t.strip()) < 50:
                pix = page.get_pixmap(dpi=150)
                t = _ocr(pix.tobytes("png"))
                ocr = True
            parts.append(t)
        if ocr:
            warnings.append("Some PDF pages had no text layer and were read by vision OCR.")
        return "\n".join(parts), ocr, warnings
    if name.endswith(".docx") or data[:2] == b"PK":
        import docx
        d = docx.Document(io.BytesIO(data))
        lines = [p.text for p in d.paragraphs]
        for tbl in d.tables:
            for row in tbl.rows:
                lines.append(" | ".join(c.text for c in row.cells))
        return "\n".join(lines), False, warnings
    if name.endswith((".png", ".jpg", ".jpeg", ".webp")) or data[:8] == b"\x89PNG\r\n\x1a\n" or data[:3] == b"\xff\xd8\xff":
        warnings.append("Image input was read by vision OCR; check the extracted profile.")
        return _ocr(data), True, warnings
    if name.endswith((".txt", ".md")) or not name:
        try:
            return data.decode("utf-8"), False, warnings
        except UnicodeDecodeError:
            return data.decode("latin-1"), False, warnings
    raise NotAJD("unsupported", f"Unsupported file type: {filename}. Use text, PDF, DOCX, PNG or JPG.")


# ---------------------------------------------------------------- text -> profile
class LLMProfile(BaseModel):
    is_job_description: bool = True
    reason_if_not: str = ""
    title: str = ""
    job_family: str | None = None
    seniority: str = "unknown"
    must_have_skills: list[str] = Field(default_factory=list)
    nice_to_have_skills: list[str] = Field(default_factory=list)
    years_experience: int | None = None
    location: str | None = None
    work_mode: str = "unknown"
    employment_type: str | None = None
    summary: str = ""


PROFILE_SYSTEM = (
    "You read a job description and return ONLY JSON describing the ROLE (not the company). Fields: "
    "is_job_description (bool), reason_if_not (str), title (str), job_family (one of software, data, product, design, "
    "marketing, sales, finance, operations, hr, healthcare, legal, education, customer, consulting, other), "
    "seniority (intern|junior|mid|senior|lead|principal|manager|director|unknown), must_have_skills ([str]: concrete "
    "skills/tools/languages/domains that are REQUIRED), nice_to_have_skills ([str]: preferred/bonus), "
    "years_experience (int|null: minimum required), location (str|null: where the ROLE is based, not company HQ), "
    "work_mode (remote|hybrid|onsite|unknown), employment_type (str|null), summary (<= 40 words, what the role does). "
    "Ignore benefits, company boilerplate and equal-opportunity text. Never include soft skills. Use only the text given."
)


def _deterministic(text: str) -> LLMProfile:
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    first = lines[0] if lines else ""
    title = re.split(r"\s[-|–—]\s|\(", first)[0].strip()
    loc = None
    m = re.search(r"[-|–—]\s*([A-Z][A-Za-z .]+(?:,\s*[A-Z][A-Za-z .]+)?)\s*(\(|$)", first)
    if m and not re.search(r"(?i)remote|hybrid|on-?site", m.group(1)):
        loc = m.group(1).strip()
    return LLMProfile(title=title, location=loc, years_experience=years_of(text),
                      work_mode=work_mode_of(first, None, text, None, None))


def profile_from_text(text: str, *, client=None, use_llm: bool | None = None,
                      settings: Settings | None = None) -> tuple[JDProfile, list[str]]:
    """-> (profile, warnings). Raises NotAJD with a specific reason."""
    s = settings or get_settings()
    warnings: list[str] = []
    raw = (text or "").strip()
    if not raw:
        raise NotAJD("empty", "The job description is empty.")
    clean, pii = strip_pii(raw)
    if any(pii.values()):
        warnings.append(f"Removed personal data before analysis: {pii['emails']} emails, {pii['phones']} phone numbers, "
                        f"{pii['urls']} links.")
    if len(clean) < 150:
        raise NotAJD("too_short", "This text is too short to be a job description (under 150 characters). "
                                  "Paste the full JD including requirements.")
    d = get_dictionary()
    focus = strip_boilerplate(clean)
    dict_skills = d.find(focus)

    if use_llm is None:
        use_llm = bool(s.openrouter_api_key)
    if use_llm:
        if client is None:
            from .openrouter import get_client
            client = get_client()
        lp: LLMProfile = client.chat_json(s.extract_model, PROFILE_SYSTEM, focus[:12000], schema=LLMProfile,
                                          max_tokens=900, purpose="extract_jd")
        if not lp.is_job_description:
            raise NotAJD("not_a_jd", f"This does not look like a job description: {lp.reason_if_not or 'no role found'}.")
    else:
        lp = _deterministic(focus)
        warnings.append("No OPENROUTER_API_KEY: profile extracted with rules only (less accurate).")

    must_k, _ = d.canonicalise(lp.must_have_skills)
    nice_k, _ = d.canonicalise(lp.nice_to_have_skills)
    must = [k for k in must_k if d.grounded(k, focus)]
    nice = [k for k in nice_k if d.grounded(k, focus) and k not in must]
    rest = [k for k in dict_skills if k not in must and k not in nice]
    if rest:
        r_must, r_nice = split_skills(focus, rest)
        must += r_must
        nice += r_nice
    if not lp.title.strip() or (len(must) + len(nice)) < 2:
        raise NotAJD("not_a_jd", "Could not find a job title and at least 2 concrete skills. "
                                 "Is this a job description? Try pasting the requirements section too.")

    loc: Location | None = parse_location(lp.location) if lp.location else None
    years = lp.years_experience if lp.years_experience is not None else years_of(focus)
    seniority = lp.seniority if lp.seniority in {"intern", "junior", "mid", "senior", "lead", "principal", "manager",
                                                 "director"} else seniority_of(lp.title, None, years)
    work_mode = lp.work_mode if lp.work_mode in {"remote", "hybrid", "onsite"} else work_mode_of(lp.title, lp.location, focus)
    prof = JDProfile(title=lp.title.strip(), title_canonical=canonical_title(lp.title), job_family=lp.job_family,
                     seniority=seniority, must_have_skills=must[:15], nice_to_have_skills=nice[:10],
                     years_experience=years, location=loc, work_mode=work_mode,
                     employment_type=lp.employment_type, summary=" ".join((lp.summary or "").split()[:40]))
    if not prof.summary:
        from .enrich import deterministic_summary
        prof.summary = deterministic_summary(focus, 40)
    return prof, warnings
