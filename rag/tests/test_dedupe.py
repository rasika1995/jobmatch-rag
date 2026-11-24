from app.dedupe import dedupe
from app.normalise import normalise


def test_duplicate_pair_merges_and_keeps_both_links(raw_postings):
    a, b = normalise(raw_postings[0]), normalise(raw_postings[1])   # same job via LinkedIn and company site
    out, merged = dedupe([b, a])
    assert merged == 1 and len(out) == 1
    job = out[0]
    assert len(job.sources) == 2
    assert job.sources[0].is_linkedin, "LinkedIn source must be listed first"
    assert job.posted_at.day == 17, "earliest posted_at is kept"


def test_same_company_different_city_is_not_a_duplicate(raw_postings):
    a = normalise(raw_postings[0])
    b = normalise(raw_postings[1].model_copy(update={"location_raw": "Manchester, UK", "source_job_id": "zz"}))
    out, merged = dedupe([a, b])
    assert merged == 0 and len(out) == 2


def test_pagination_repeat_is_collapsed(raw_postings):
    a = normalise(raw_postings[2])
    out, merged = dedupe([a, normalise(raw_postings[2])])
    assert len(out) == 1 and merged == 1
