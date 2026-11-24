"""E4: every input format -> text -> validated profile; junk refused with distinct reasons."""
from pathlib import Path

import pytest

from app.jd_parse import NotAJD, extract_text, profile_from_text

FX = Path(__file__).parent / "fixtures"


@pytest.mark.parametrize("name,ocr", [("jd_senior_data_engineer.txt", False), ("jd_sample.pdf", False),
                                      ("jd_sample.docx", False), ("jd_screenshot.png", True)])
def test_all_formats_produce_text(fake, name, ocr):
    text, ocr_used, _ = extract_text((FX / name).read_bytes(), name, client=fake)
    assert "Data Engineer" in text and ocr_used == ocr


def test_scanned_pdf_falls_back_to_vision_ocr(fake, tmp_path):
    import pymupdf
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_image(page.rect, filename=str(FX / "jd_screenshot.png"))   # image-only page, no text layer
    text, ocr_used, warnings = extract_text(doc.tobytes(), "scan.pdf", client=fake)
    assert ocr_used and "ocr" in fake.calls and warnings


def test_profile_from_llm(fake):
    prof, _ = profile_from_text((FX / "jd_senior_data_engineer.txt").read_text(), client=fake, use_llm=True)
    assert prof.title == "Senior Data Engineer" and prof.title_canonical == "data engineer"
    assert prof.seniority == "senior"
    assert {"Python", "SQL", "Apache Spark", "Airflow", "AWS"} <= set(prof.must_have_skills + prof.nice_to_have_skills)
    assert prof.location and prof.location.country_code == "GB"
    assert prof.work_mode == "hybrid"


def test_profile_rules_only_without_key(fake):
    prof, warnings = profile_from_text((FX / "jd_senior_data_engineer.txt").read_text(), client=fake, use_llm=False)
    assert prof.title == "Senior Data Engineer" and len(prof.must_have_skills) >= 3
    assert any("rules only" in w for w in warnings) and "extract_jd" not in fake.calls


@pytest.mark.parametrize("text,code", [
    ("", "empty"),
    ("Data engineer. Python.", "too_short"),
    ((FX / "jd_junk.txt").read_text() * 2, "not_a_jd"),
])
def test_junk_refused_with_distinct_reasons(fake, text, code):
    with pytest.raises(NotAJD) as e:
        profile_from_text(text, client=fake, use_llm=True)
    assert e.value.code == code


def test_unsupported_file_type():
    with pytest.raises(NotAJD) as e:
        extract_text(b"\x00\x01binary", "file.xlsx")
    assert e.value.code == "unsupported"
