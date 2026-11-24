"""User-supplied postings: a job URL (LinkedIn or other) plus the description text the user
copied themselves. Nothing is fetched."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from ..config import Settings, get_settings
from ..schemas import RawPosting
from .base import is_linkedin_url


def manual_posting(url: str, title: str, company: str, description: str, location: str | None = None,
                   posted_at: str | None = None) -> RawPosting:
    jid = hashlib.sha1(url.strip().encode()).hexdigest()[:16]
    return RawPosting(source="manual", source_job_id=jid, url=url.strip(), is_linkedin=is_linkedin_url(url),
                      fetched_at=datetime.now(timezone.utc), title=title, company=company,
                      location_raw=location, description=description, posted_at_raw=posted_at)


class ManualSource:
    """Reads data/raw/manual/*.json (each: {url,title,company,description,location?,posted_at?})."""
    name = "manual"

    def __init__(self, settings: Settings | None = None):
        self.s = settings or get_settings()
        self.dir = Path(self.s.data_dir) / "raw" / "manual"

    def available(self) -> tuple[bool, str]:
        n = len(list(self.dir.glob("*.json"))) if self.dir.exists() else 0
        return True, f"{n} manual files"

    def search(self, query: str = "", location: str | None = None, page: int = 1,
               date_posted: str = "week") -> list[RawPosting]:
        return self.load_all()

    def load_all(self) -> list[RawPosting]:
        out: list[RawPosting] = []
        if not self.dir.exists():
            return out
        for p in sorted(self.dir.glob("*.json")):
            items = json.loads(p.read_text(encoding="utf-8"))
            for it in items if isinstance(items, list) else [items]:
                rp = manual_posting(it["url"], it.get("title", ""), it.get("company", ""),
                                    it.get("description", ""), it.get("location"), it.get("posted_at"))
                rp.raw_ref = str(p.relative_to(self.s.data_dir)).replace("\\", "/")
                out.append(rp)
        return out
