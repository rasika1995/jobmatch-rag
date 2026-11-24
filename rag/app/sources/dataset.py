"""Offline loader for the Kaggle "LinkedIn Job Postings (2023-2024)" dataset (arshkon/linkedin-job-postings).

Download (from rag/):
    kaggle datasets download -d arshkon/linkedin-job-postings -p data/raw/linkedin_kaggle --unzip

Postings are historical: `fetched_at` is the snapshot date (latest listed_time in the file),
NOT today, and the UI labels them "snapshot".
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from ..config import Settings, get_settings
from ..schemas import RawPosting

# LinkedIn "job function" codes from mappings/skills.csv -> our job families.
FAMILY_MAP = {
    "IT": "software", "ENG": "software", "SCI": "data", "ANLS": "data", "RSCH": "data",
    "PRDM": "product", "DSGN": "design", "ART": "design", "MRKT": "marketing", "ADVR": "marketing",
    "PR": "marketing", "SALE": "sales", "BD": "sales", "FIN": "finance", "ACCT": "finance",
    "HCPR": "healthcare", "HR": "hr", "MGMT": "operations", "PRJM": "operations", "SUPL": "operations",
    "MNFC": "operations", "PROD": "operations", "DIST": "operations", "CUST": "customer", "ADM": "admin",
    "LGL": "legal", "EDU": "education", "WRT": "marketing", "CNSL": "consulting", "QA": "software",
    "TRNG": "education", "STRA": "consulting", "GENB": "operations", "PRCH": "operations", "OTHR": "other",
}

USECOLS = ["job_id", "company_name", "title", "description", "max_salary", "min_salary", "pay_period",
           "currency", "location", "formatted_work_type", "remote_allowed", "job_posting_url",
           "application_url", "expiry", "closed_time", "formatted_experience_level", "skills_desc",
           "listed_time", "original_listed_time"]


def find_file(root: Path, name: str) -> Path | None:
    hits = sorted(root.rglob(name))
    return hits[0] if hits else None


class DatasetSource:
    name = "dataset"

    def __init__(self, settings: Settings | None = None, root: Path | None = None):
        self.s = settings or get_settings()
        self.root = root or Path(self.s.data_dir) / "raw" / "linkedin_kaggle"

    def available(self) -> tuple[bool, str]:
        p = find_file(self.root, "postings.csv")
        return (True, f"found {p.name}") if p else (False, f"postings.csv not found under {self.root}")

    def search(self, query: str = "", location: str | None = None, page: int = 1,
               date_posted: str = "week") -> list[RawPosting]:
        return []  # the dataset is bulk-loaded, not searched

    def load(self, limit: int | None = 5000, seed: int = 42) -> tuple[list[RawPosting], datetime]:
        import pandas as pd

        path = find_file(self.root, "postings.csv")
        if not path:
            raise FileNotFoundError(f"postings.csv not found under {self.root}. See the docstring to download it.")
        cols = pd.read_csv(path, nrows=0).columns
        df = pd.read_csv(path, usecols=[c for c in USECOLS if c in cols], dtype={"job_id": str})
        df = df.dropna(subset=["title", "description"])

        family = self._families(path.parent.parent if path.parent.name == "postings" else path.parent)
        df["job_family"] = df["job_id"].map(family).fillna("other")
        if limit and len(df) > limit:   # stratified sample across job families
            per = max(1, limit // max(1, df["job_family"].nunique()))
            parts = [g.sample(min(len(g), per), random_state=seed) for _, g in df.groupby("job_family")]
            df = pd.concat(parts).head(limit)

        snap_ms = pd.to_numeric(df.get("listed_time"), errors="coerce").max()
        snapshot = (datetime.fromtimestamp(snap_ms / 1000, tz=timezone.utc)
                    if snap_ms == snap_ms else datetime.now(timezone.utc))
        ref = str(path.relative_to(self.s.data_dir)).replace("\\", "/") if path.is_relative_to(self.s.data_dir) else str(path)

        out: list[RawPosting] = []
        for r in df.to_dict(orient="records"):
            url = r.get("job_posting_url") if isinstance(r.get("job_posting_url"), str) else None
            closed = isinstance(r.get("closed_time"), (int, float)) and r.get("closed_time") == r.get("closed_time")
            remote = r.get("remote_allowed")
            out.append(RawPosting(
                source="linkedin_dataset", source_job_id=str(r["job_id"]), url=url,
                is_linkedin=bool(url and "linkedin.com" in url), fetched_at=snapshot, raw_ref=ref,
                title=str(r["title"]), company=str(r.get("company_name") or ""),
                location_raw=r.get("location") if isinstance(r.get("location"), str) else None,
                description=str(r["description"]),
                posted_at_raw=r.get("original_listed_time") or r.get("listed_time"),
                expires_at_raw=r.get("expiry"),
                is_remote=True if remote == 1 or remote == 1.0 else None,
                seniority_raw=r.get("formatted_experience_level") if isinstance(r.get("formatted_experience_level"), str) else None,
                employment_type_raw=r.get("formatted_work_type") if isinstance(r.get("formatted_work_type"), str) else None,
                salary_min=_num(r.get("min_salary")), salary_max=_num(r.get("max_salary")),
                salary_currency=r.get("currency") if isinstance(r.get("currency"), str) else None,
                salary_period=r.get("pay_period") if isinstance(r.get("pay_period"), str) else None,
                skills_seed=[s for s in str(r.get("skills_desc") or "").split(",") if 1 < len(s.strip()) < 40][:20]
                if isinstance(r.get("skills_desc"), str) else [],
                closed=bool(closed),
                job_family=r.get("job_family"),
            ))
        return out, snapshot

    def _families(self, base: Path) -> dict[str, str]:
        import pandas as pd
        p = find_file(self.root, "job_skills.csv")
        if not p:
            return {}
        js = pd.read_csv(p, dtype={"job_id": str})
        js["fam"] = js["skill_abr"].map(FAMILY_MAP).fillna("other")
        # first listed function wins
        return js.drop_duplicates("job_id").set_index("job_id")["fam"].to_dict()


def _num(v) -> float | None:
    try:
        f = float(v)
        return f if f == f else None
    except (TypeError, ValueError):
        return None
