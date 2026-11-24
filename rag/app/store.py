"""Vector-store interface with two backends (in-memory persisted to disk, and Qdrant).

PROVENANCE FENCE: every write is validated; a point missing source / source_job_id / url /
fetched_at / status / embed_model is rejected (fail closed) and logged to data/rejects.jsonl.
The embedding model that built the index is recorded; querying with a different model raises IndexMismatch.
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np

from .config import Settings, get_settings
from .schemas import JobPosting

REQUIRED_PAYLOAD = ("job_uid", "primary_source", "primary_source_job_id", "primary_url", "fetched_at",
                    "status", "posted_at", "embed_model")
FILTER_FIELDS = ("status", "posted_at", "country_code", "work_mode", "seniority", "job_family", "is_linkedin")


class ProvenanceError(ValueError):
    pass


class IndexMismatch(RuntimeError):
    pass


def _ts(dt: datetime | None) -> int | None:
    return int(dt.timestamp()) if dt else None


def to_payload(p: JobPosting, embed_model: str, embed_dims: int, artefact_path: str) -> dict[str, Any]:
    prim = p.primary
    return {
        "job_uid": p.job_uid, "title_canonical": p.title_canonical, "title_original": p.title_original,
        "company": p.company, "country_code": p.location.country_code, "city": p.location.city,
        "work_mode": p.work_mode, "seniority": p.seniority, "job_family": p.job_family,
        "skills": p.skills + p.skills_nice, "search_text": p.search_text,
        "posted_at": _ts(p.posted_at) or _ts(prim.fetched_at), "last_verified_at": _ts(p.last_verified_at),
        "status": p.status, "is_linkedin": p.is_linkedin,
        "primary_source": prim.source, "primary_source_job_id": prim.source_job_id, "primary_url": prim.url,
        "fetched_at": _ts(prim.fetched_at), "artefact_path": artefact_path,
        # Snapshot (dataset) postings are judged fresh relative to the snapshot date, not today.
        "is_snapshot": prim.source == "linkedin_dataset",
        "snapshot_age_days": (round((prim.fetched_at - p.posted_at).total_seconds() / 86400, 2)
                              if prim.source == "linkedin_dataset" and p.posted_at else None),
        "embed_model": embed_model, "embed_dims": embed_dims,
    }


def validate_payload(pl: dict[str, Any]) -> None:
    missing = [k for k in REQUIRED_PAYLOAD if pl.get(k) in (None, "")]
    if missing:
        raise ProvenanceError(f"rejected {pl.get('job_uid') or '?'}: missing {', '.join(missing)}")
    if not str(pl["primary_url"]).startswith(("http://", "https://")):
        raise ProvenanceError(f"rejected {pl['job_uid']}: invalid url")


def matches_filter(pl: dict[str, Any], f: dict[str, Any]) -> bool:
    """Reference implementation of the filter semantics (Qdrant backend mirrors it)."""
    if f.get("status") and pl.get("status") != f["status"]:
        return False
    if f.get("posted_after") is not None and (pl.get("posted_at") or 0) < f["posted_after"]:
        snap_ok = (f.get("snapshot_max_age_days") is not None and pl.get("is_snapshot")
                   and pl.get("snapshot_age_days") is not None
                   and pl["snapshot_age_days"] <= f["snapshot_max_age_days"])
        if not snap_ok:
            return False
    if f.get("posted_before") is not None and (pl.get("posted_at") or 0) > f["posted_before"]:
        return False
    if f.get("work_modes") and pl.get("work_mode") not in f["work_modes"]:
        return False
    if f.get("country_codes"):
        cc = pl.get("country_code")
        if cc not in f["country_codes"] and not (cc is None and pl.get("work_mode") == "remote"):
            return False
    if f.get("seniorities") and pl.get("seniority") not in f["seniorities"] + ["unknown"]:
        return False
    if f.get("is_linkedin") and not pl.get("is_linkedin"):
        return False
    if f.get("exclude_uids") and pl.get("job_uid") in f["exclude_uids"]:
        return False
    return True


class BaseStore:
    def __init__(self, settings: Settings | None = None):
        self.s = settings or get_settings()
        self.data = Path(self.s.data_dir)
        self.meta_path = self.data / f"index_meta_{self.s.vector_backend}_{self.s.qdrant_collection}.json"
        self.rejects_path = self.data / "rejects.jsonl"

    # -- metadata / model check
    def meta(self) -> dict:
        return json.loads(self.meta_path.read_text()) if self.meta_path.exists() else {}

    def _write_meta(self, meta: dict) -> None:
        self.meta_path.parent.mkdir(parents=True, exist_ok=True)
        self.meta_path.write_text(json.dumps(meta, indent=1))

    def check_model(self, embed_model: str, dims: int | None) -> None:
        m = self.meta()
        if not m:
            raise IndexMismatch("No index found. Build it first: python scripts/build_index.py")
        if m.get("embed_model") != embed_model or (dims and m.get("embed_dims") != dims):
            raise IndexMismatch(
                f"Index was built with {m.get('embed_model')} ({m.get('embed_dims')} dims) but EMBED_MODEL is "
                f"{embed_model} ({dims} dims). Rebuild the index: python scripts/build_index.py --reset")

    def log_reject(self, job_uid: str | None, reason: str, stage: str) -> None:
        self.rejects_path.parent.mkdir(parents=True, exist_ok=True)
        with self.rejects_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"ts": datetime.now(timezone.utc).isoformat(), "stage": stage,
                                "job_uid": job_uid, "reason": reason}) + "\n")

    def write_artefact(self, p: JobPosting) -> str:
        d = self.data / "postings"
        d.mkdir(parents=True, exist_ok=True)
        (d / f"{p.job_uid}.json").write_text(p.model_dump_json(), encoding="utf-8")
        return f"postings/{p.job_uid}.json"

    def load_artefact(self, job_uid: str) -> JobPosting | None:
        p = self.data / "postings" / f"{job_uid}.json"
        if not p.exists():
            return None
        return JobPosting.model_validate_json(p.read_text(encoding="utf-8"))

    def upsert_postings(self, postings: list[JobPosting], vectors: list[list[float]], embed_model: str) -> tuple[int, int]:
        """Validate (fail closed), write artefacts, upsert. -> (written, rejected)."""
        ok_payloads, ok_vecs, rejected = [], [], 0
        dims = len(vectors[0]) if vectors else 0
        for p, v in zip(postings, vectors):
            try:
                pl = to_payload(p, embed_model, len(v), f"postings/{p.job_uid}.json")
                validate_payload(pl)
                if len(v) != dims:
                    raise ProvenanceError(f"rejected {p.job_uid}: vector dim {len(v)} != {dims}")
            except ProvenanceError as e:
                self.log_reject(p.job_uid, str(e), "upsert")
                rejected += 1
                continue
            self.write_artefact(p)
            ok_payloads.append(pl)
            ok_vecs.append(v)
        if ok_payloads:
            self._upsert(ok_payloads, ok_vecs)
        return len(ok_payloads), rejected

    # -- backend API
    def reset(self, dims: int, embed_model: str) -> None: ...
    def _upsert(self, payloads: list[dict], vectors: list[list[float]]) -> None: ...
    def search(self, vector: list[float], flt: dict, k: int) -> list[tuple[dict, float]]: ...
    def scroll(self, flt: dict, limit: int = 5000) -> list[dict]: ...
    def get(self, job_uid: str) -> dict | None: ...
    def count(self) -> int: ...
    def set_status(self, job_uid: str, status: str) -> None: ...
    def delete(self, job_uids: list[str]) -> None: ...
    def ping(self) -> tuple[bool, str]: ...


class MemoryStore(BaseStore):
    """In-memory cosine index persisted to data/index/ (npy + json). Fine up to ~100k postings."""

    def __init__(self, settings: Settings | None = None):
        super().__init__(settings)
        self.dir = self.data / "index" / self.s.qdrant_collection
        self.payloads: list[dict] = []
        self.vectors = np.zeros((0, 0), dtype=np.float32)
        self.pos: dict[str, int] = {}
        self._load()

    def _load(self) -> None:
        pj, pv = self.dir / "payloads.json", self.dir / "vectors.npy"
        if pj.exists() and pv.exists():
            self.payloads = json.loads(pj.read_text(encoding="utf-8"))
            self.vectors = np.load(pv)
            self.pos = {p["job_uid"]: i for i, p in enumerate(self.payloads)}

    def _save(self) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        (self.dir / "payloads.json").write_text(json.dumps(self.payloads), encoding="utf-8")
        np.save(self.dir / "vectors.npy", self.vectors)

    def reset(self, dims: int, embed_model: str) -> None:
        self.payloads, self.pos = [], {}
        self.vectors = np.zeros((0, dims), dtype=np.float32)
        self._save()
        self._write_meta({"backend": "memory", "embed_model": embed_model, "embed_dims": dims,
                          "created_at": datetime.now(timezone.utc).isoformat()})

    def _upsert(self, payloads: list[dict], vectors: list[list[float]]) -> None:
        arr = np.asarray(vectors, dtype=np.float32)
        if self.vectors.size == 0:
            self.vectors = np.zeros((0, arr.shape[1]), dtype=np.float32)
        new_rows = []
        for pl, v in zip(payloads, arr):
            i = self.pos.get(pl["job_uid"])
            if i is not None:
                self.payloads[i] = pl
                self.vectors[i] = v
            else:
                self.pos[pl["job_uid"]] = len(self.payloads) + len(new_rows)
                new_rows.append((pl, v))
        if new_rows:
            self.payloads.extend(pl for pl, _ in new_rows)
            self.vectors = np.vstack([self.vectors, np.stack([v for _, v in new_rows])])
        self._save()

    def search(self, vector: list[float], flt: dict, k: int) -> list[tuple[dict, float]]:
        if not self.payloads:
            return []
        idx = [i for i, pl in enumerate(self.payloads) if matches_filter(pl, flt)]
        if not idx:
            return []
        q = np.asarray(vector, dtype=np.float32)
        q = q / (np.linalg.norm(q) or 1.0)
        sub = self.vectors[idx]
        norms = np.linalg.norm(sub, axis=1)
        norms[norms == 0] = 1.0
        sims = (sub @ q) / norms
        order = np.argsort(-sims)[:k]
        return [(self.payloads[idx[o]], float(sims[o])) for o in order]

    def scroll(self, flt: dict, limit: int = 5000) -> list[dict]:
        return [pl for pl in self.payloads if matches_filter(pl, flt)][:limit]

    def get(self, job_uid: str) -> dict | None:
        i = self.pos.get(job_uid)
        return self.payloads[i] if i is not None else None

    def count(self) -> int:
        return len(self.payloads)

    def set_status(self, job_uid: str, status: str) -> None:
        i = self.pos.get(job_uid)
        if i is not None:
            self.payloads[i]["status"] = status
            self._save()

    def delete(self, job_uids: list[str]) -> None:
        drop = {self.pos[u] for u in job_uids if u in self.pos}
        if not drop:
            return
        keep = [i for i in range(len(self.payloads)) if i not in drop]
        self.payloads = [self.payloads[i] for i in keep]
        self.vectors = self.vectors[keep] if keep else np.zeros((0, self.vectors.shape[1]), dtype=np.float32)
        self.pos = {p["job_uid"]: i for i, p in enumerate(self.payloads)}
        self._save()

    def ping(self) -> tuple[bool, str]:
        return True, f"memory index, {self.count()} postings"


class QdrantStore(BaseStore):
    def __init__(self, settings: Settings | None = None):
        super().__init__(settings)
        from qdrant_client import QdrantClient
        self.c = QdrantClient(url=self.s.qdrant_url, timeout=30)
        self.coll = self.s.qdrant_collection

    @staticmethod
    def _pid(job_uid: str) -> str:
        return str(uuid.uuid5(uuid.NAMESPACE_URL, job_uid))

    def reset(self, dims: int, embed_model: str) -> None:
        from qdrant_client import models as m
        if self.c.collection_exists(self.coll):
            self.c.delete_collection(self.coll)
        self.c.create_collection(self.coll, vectors_config=m.VectorParams(size=dims, distance=m.Distance.COSINE))
        schema = {"status": m.PayloadSchemaType.KEYWORD, "posted_at": m.PayloadSchemaType.INTEGER,
                  "country_code": m.PayloadSchemaType.KEYWORD, "work_mode": m.PayloadSchemaType.KEYWORD,
                  "seniority": m.PayloadSchemaType.KEYWORD, "job_family": m.PayloadSchemaType.KEYWORD,
                  "is_linkedin": m.PayloadSchemaType.BOOL, "job_uid": m.PayloadSchemaType.KEYWORD,
                  "is_snapshot": m.PayloadSchemaType.BOOL, "snapshot_age_days": m.PayloadSchemaType.FLOAT}
        for field, t in schema.items():
            self.c.create_payload_index(self.coll, field_name=field, field_schema=t)
        self._write_meta({"backend": "qdrant", "embed_model": embed_model, "embed_dims": dims,
                          "collection": self.coll, "created_at": datetime.now(timezone.utc).isoformat()})

    def _upsert(self, payloads: list[dict], vectors: list[list[float]]) -> None:
        from qdrant_client import models as m
        pts = [m.PointStruct(id=self._pid(pl["job_uid"]), vector=v, payload=pl) for pl, v in zip(payloads, vectors)]
        for i in range(0, len(pts), 256):
            self.c.upsert(self.coll, points=pts[i:i + 256])

    def _filter(self, f: dict):
        from qdrant_client import models as m
        must, must_not = [], []
        if f.get("status"):
            must.append(m.FieldCondition(key="status", match=m.MatchValue(value=f["status"])))
        if f.get("posted_after") is not None:
            recent = m.FieldCondition(key="posted_at", range=m.Range(gte=f["posted_after"]))
            if f.get("snapshot_max_age_days") is not None:
                must.append(m.Filter(should=[recent, m.Filter(must=[
                    m.FieldCondition(key="is_snapshot", match=m.MatchValue(value=True)),
                    m.FieldCondition(key="snapshot_age_days", range=m.Range(lte=f["snapshot_max_age_days"]))])]))
            else:
                must.append(recent)
        if f.get("posted_before") is not None:
            must.append(m.FieldCondition(key="posted_at", range=m.Range(lte=f["posted_before"])))
        if f.get("work_modes"):
            must.append(m.FieldCondition(key="work_mode", match=m.MatchAny(any=f["work_modes"])))
        if f.get("country_codes"):
            must.append(m.Filter(should=[
                m.FieldCondition(key="country_code", match=m.MatchAny(any=f["country_codes"])),
                m.Filter(must=[m.IsNullCondition(is_null=m.PayloadField(key="country_code")),
                               m.FieldCondition(key="work_mode", match=m.MatchValue(value="remote"))])]))
        if f.get("seniorities"):
            must.append(m.FieldCondition(key="seniority", match=m.MatchAny(any=f["seniorities"] + ["unknown"])))
        if f.get("is_linkedin"):
            must.append(m.FieldCondition(key="is_linkedin", match=m.MatchValue(value=True)))
        if f.get("exclude_uids"):
            must_not.append(m.FieldCondition(key="job_uid", match=m.MatchAny(any=list(f["exclude_uids"]))))
        return m.Filter(must=must or None, must_not=must_not or None)

    def search(self, vector: list[float], flt: dict, k: int) -> list[tuple[dict, float]]:
        res = self.c.query_points(self.coll, query=vector, query_filter=self._filter(flt), limit=k, with_payload=True)
        return [(p.payload, float(p.score)) for p in res.points]

    def scroll(self, flt: dict, limit: int = 5000) -> list[dict]:
        out, offset = [], None
        while len(out) < limit:
            pts, offset = self.c.scroll(self.coll, scroll_filter=self._filter(flt), limit=min(512, limit - len(out)),
                                        offset=offset, with_payload=True, with_vectors=False)
            out.extend(p.payload for p in pts)
            if offset is None:
                break
        return out

    def get(self, job_uid: str) -> dict | None:
        pts = self.c.retrieve(self.coll, ids=[self._pid(job_uid)], with_payload=True)
        return pts[0].payload if pts else None

    def count(self) -> int:
        return self.c.count(self.coll, exact=True).count if self.c.collection_exists(self.coll) else 0

    def set_status(self, job_uid: str, status: str) -> None:
        self.c.set_payload(self.coll, payload={"status": status}, points=[self._pid(job_uid)])

    def delete(self, job_uids: list[str]) -> None:
        from qdrant_client import models as m
        self.c.delete(self.coll, points_selector=m.PointIdsList(points=[self._pid(u) for u in job_uids]))

    def ping(self) -> tuple[bool, str]:
        try:
            self.c.get_collections()
            return True, f"qdrant at {self.s.qdrant_url}, {self.count()} postings"
        except Exception as e:  # noqa: BLE001
            return False, f"qdrant unreachable at {self.s.qdrant_url}: {e}"


_store: BaseStore | None = None


def get_store(settings: Settings | None = None, fresh: bool = False) -> BaseStore:
    global _store
    if _store is None or fresh or settings is not None:
        s = settings or get_settings()
        _store = QdrantStore(s) if s.vector_backend == "qdrant" else MemoryStore(s)
    return _store


def set_store(store: BaseStore | None) -> None:
    global _store
    _store = store
