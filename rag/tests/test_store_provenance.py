"""E3.2 / E4 provenance fence: broken postings are refused at write time; model mismatch is refused at query time."""
import json

import pytest

from app.normalise import normalise
from app.store import IndexMismatch, MemoryStore, ProvenanceError, to_payload, validate_payload


def test_posting_without_url_is_rejected_at_normalise_and_logged(built_index, settings):
    st, stats = built_index
    assert stats["rejected_normalise"].get("missing provenance") == 1
    rejects = [json.loads(l) for l in (settings.data_dir / "rejects.jsonl").read_text().splitlines()]
    assert any("url" in r["reason"] for r in rejects)
    assert st.get(normalise.__module__) is None


def test_store_refuses_point_with_missing_url(settings, fake, raw_postings):
    st = MemoryStore(settings)
    st.reset(256, "fake-embed")
    p = normalise(raw_postings[2])
    p.sources[0].url = ""          # break provenance after normalisation
    written, rejected = st.upsert_postings([p], fake.embed(["x"]), "fake-embed")
    assert (written, rejected) == (0, 1) and st.count() == 0
    assert "missing primary_url" in (settings.data_dir / "rejects.jsonl").read_text()


def test_validate_payload_requires_every_field(raw_postings):
    pl = to_payload(normalise(raw_postings[2]), "m", 4, "postings/x.json")
    validate_payload(pl)
    for k in ("primary_source", "primary_source_job_id", "fetched_at", "status"):
        bad = dict(pl, **{k: None})
        with pytest.raises(ProvenanceError):
            validate_payload(bad)


def test_model_mismatch_refused(built_index, settings):
    st, _ = built_index
    st.check_model("fake-embed", 256)
    with pytest.raises(IndexMismatch, match="Rebuild"):
        st.check_model("nvidia/other-embedder:free", 256)


def test_rebuild_twice_gives_same_count(settings, fake, raw_postings):
    from app.pipeline import ingest
    st = MemoryStore(settings)
    for _ in range(2):
        st.reset(256, "fake-embed")
        ingest(raw_postings, store=st, client=fake, settings=settings, use_llm=False, log=lambda *_: None)
        counts = st.count()
    assert counts == 10   # 12 fixtures - 1 rejected (no URL) - 1 duplicate merged


def test_memory_index_persists(built_index, settings):
    st, _ = built_index
    again = MemoryStore(settings)
    assert again.count() == st.count() > 0
