"""JobSource contract, per-source monthly budgets, raw-response archiving.

COMPLIANCE FENCE: no connector may request a linkedin.com host. LinkedIn listings arrive only
through licensed job-search APIs or public datasets; LinkedIn URLs are stored as strings and
opened by the user. tests/test_no_linkedin_fetch.py enforces this.
"""
from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Protocol
from urllib.parse import urlparse

import httpx

from ..config import Settings, get_settings
from ..schemas import RawPosting


class UpstreamSourceError(RuntimeError):
    def __init__(self, source: str, message: str):
        self.source = source
        super().__init__(f"[{source}] {message}")


class BudgetExceeded(UpstreamSourceError):
    pass


FORBIDDEN_HOSTS = ("linkedin.com",)


def is_linkedin_url(url: str | None) -> bool:
    if not url:
        return False
    host = (urlparse(url).hostname or "").lower()
    return host == "linkedin.com" or host.endswith(".linkedin.com")


def guarded_get(source: str, url: str, **kwargs) -> httpx.Response:
    """The only HTTP GET connectors may use. Refuses linkedin.com hosts outright."""
    host = (urlparse(url).hostname or "").lower()
    if any(host == h or host.endswith("." + h) for h in FORBIDDEN_HOSTS):
        raise UpstreamSourceError(source, f"refusing to fetch {host}: forbidden by the compliance fence")
    return httpx.get(url, timeout=kwargs.pop("timeout", 30), **kwargs)


class JobSource(Protocol):
    name: str

    def available(self) -> tuple[bool, str]: ...
    def search(self, query: str, location: str | None = None, page: int = 1,
               date_posted: str = "week") -> list[RawPosting]: ...


class Budget:
    """Monthly call cap per source, counted from data/usage.jsonl."""

    def __init__(self, source: str, settings: Settings | None = None):
        self.source = source
        self.s = settings or get_settings()
        self.path = Path(self.s.data_dir) / "usage.jsonl"

    def used_this_month(self) -> int:
        if not self.path.exists():
            return 0
        month = datetime.now(timezone.utc).strftime("%Y-%m")
        n = 0
        with self.path.open(encoding="utf-8") as f:
            for line in f:
                try:
                    r = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if r.get("provider") == self.source and str(r.get("ts", "")).startswith(month):
                    n += 1
        return n

    def limit(self) -> int | None:
        return self.s.budget_for(self.source)

    def remaining(self) -> int | None:
        lim = self.limit()
        return None if lim is None else max(0, lim - self.used_this_month())

    def check(self) -> None:
        rem = self.remaining()
        if rem is not None and rem <= 0:
            raise BudgetExceeded(self.source, f"monthly budget of {self.limit()} calls exhausted "
                                              f"(SOURCE_MONTHLY_BUDGET_{self.source.upper()})")

    def record(self, ok: bool, ms: float, query: str, err: str = "") -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        rec = {"ts": datetime.now(timezone.utc).isoformat(), "provider": self.source, "kind": "search",
               "ok": ok, "ms": round(ms, 1), "query": query[:120], "error": err[:200]}
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec) + "\n")


def save_raw(settings: Settings, source: str, query_key: str, payload: dict) -> str:
    import hashlib
    day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    d = Path(settings.data_dir) / "raw" / source / day
    d.mkdir(parents=True, exist_ok=True)
    p = d / f"{hashlib.sha1(query_key.encode()).hexdigest()[:16]}.json"
    p.write_text(json.dumps(payload), encoding="utf-8")
    return str(p.relative_to(settings.data_dir)).replace("\\", "/")


def timed_call(budget: Budget, query: str, fn):
    budget.check()
    t0 = time.perf_counter()
    try:
        out = fn()
    except Exception as e:  # noqa: BLE001
        budget.record(False, (time.perf_counter() - t0) * 1000, query, str(e))
        raise
    budget.record(True, (time.perf_counter() - t0) * 1000, query)
    return out


def iter_nonempty(items: Iterable[RawPosting]) -> list[RawPosting]:
    return [i for i in items if i is not None]
