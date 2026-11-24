"""The ONLY module that calls the model API (OpenRouter, OpenAI-compatible).

Responsibilities: embeddings, JSON chat, vision OCR; disk caching keyed by content hash;
throttling under the free-tier requests-per-minute cap; retries with backoff; readable
errors that name the model; a usage log (data/usage.jsonl) that feeds Layer C.
"""
from __future__ import annotations

import base64
import hashlib
import json
import math
import re
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Protocol

import httpx
from pydantic import BaseModel, ValidationError
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from .config import Settings, get_settings


class UpstreamModelError(RuntimeError):
    def __init__(self, model: str, message: str, status: int | None = None):
        self.model, self.status = model, status
        super().__init__(f"[{model}] {message}")


class _Transient(Exception):
    pass


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _safe(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", name)


def l2_normalise(vec: list[float]) -> list[float]:
    n = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / n for v in vec]


def parse_json_text(text: str) -> Any:
    """Parse JSON from model output, tolerating ```json fences and surrounding prose."""
    if not text or not text.strip():
        raise ValueError("empty response (reasoning may have used the token budget)")
    t = text.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", t, re.S)
    if fence:
        t = fence.group(1).strip()
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        start = min([i for i in (t.find("{"), t.find("[")) if i >= 0], default=-1)
        end = max(t.rfind("}"), t.rfind("]"))
        if start >= 0 and end > start:
            return json.loads(t[start:end + 1])
        raise


class ModelClient(Protocol):
    def embed(self, texts: list[str], model: str | None = None) -> list[list[float]]: ...
    def chat_json(self, model: str, system: str, user: str, *, schema: type[BaseModel] | None = None,
                  max_tokens: int = 1500, purpose: str = "chat") -> Any: ...
    def vision_text(self, image_bytes: bytes, prompt: str, model: str | None = None,
                    mime: str = "image/png") -> str: ...


class OpenRouterClient:
    def __init__(self, settings: Settings | None = None):
        self.s = settings or get_settings()
        self._lock = threading.Lock()
        self._last_call = 0.0
        self.cache_dir = Path(self.s.data_dir) / "cache"
        self.usage_path = Path(self.s.data_dir) / "usage.jsonl"
        self.calls_made = 0

    # ---------------- infrastructure ----------------
    def _throttle(self) -> None:
        gap = 60.0 / max(1, self.s.requests_per_minute)
        with self._lock:
            wait = self._last_call + gap - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            self._last_call = time.monotonic()

    def _log(self, kind: str, model: str, ok: bool, ms: float, purpose: str, n: int = 1, err: str = "") -> None:
        self.usage_path.parent.mkdir(parents=True, exist_ok=True)
        rec = {"ts": datetime.now(timezone.utc).isoformat(), "provider": "openrouter", "kind": kind,
               "model": model, "purpose": purpose, "ok": ok, "ms": round(ms, 1), "items": n, "error": err[:200]}
        with self.usage_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec) + "\n")

    @retry(retry=retry_if_exception_type(_Transient), stop=stop_after_attempt(4),
           wait=wait_exponential(multiplier=2, min=3, max=30), reraise=True)
    def _post(self, path: str, payload: dict, model: str) -> dict:
        key = self.s.require_key()
        self._throttle()
        self.calls_made += 1
        try:
            r = httpx.post(f"{self.s.openrouter_base_url}{path}", json=payload, timeout=120,
                           headers={"Authorization": f"Bearer {key}", "X-Title": "JobMatch RAG"})
        except httpx.HTTPError as e:
            raise _Transient(str(e)) from e
        if r.status_code in (429, 500, 502, 503, 504):
            raise _Transient(f"HTTP {r.status_code}: {r.text[:200]}")
        if r.status_code == 404:
            raise UpstreamModelError(model, "404 No endpoints found: the slug is probably retired. "
                                            "Pick another from section 6 and update rag/.env.", 404)
        if r.status_code in (401, 403):
            raise UpstreamModelError(model, f"HTTP {r.status_code}: key rejected or not allowed for this model.",
                                     r.status_code)
        if r.status_code >= 400:
            raise UpstreamModelError(model, f"HTTP {r.status_code}: {r.text[:300]}", r.status_code)
        data = r.json()
        if isinstance(data, dict) and data.get("error"):
            err = data["error"]
            code = err.get("code") if isinstance(err, dict) else None
            if code in (429, 500, 502, 503):
                raise _Transient(str(err))
            raise UpstreamModelError(model, f"error: {err}")
        return data

    def _call(self, kind: str, path: str, payload: dict, model: str, purpose: str, n: int = 1) -> dict:
        t0 = time.perf_counter()
        try:
            data = self._post(path, payload, model)
        except _Transient as e:
            self._log(kind, model, False, (time.perf_counter() - t0) * 1000, purpose, n, str(e))
            raise UpstreamModelError(model, f"unavailable after retries: {e}") from e
        except UpstreamModelError as e:
            self._log(kind, model, False, (time.perf_counter() - t0) * 1000, purpose, n, str(e))
            raise
        self._log(kind, model, True, (time.perf_counter() - t0) * 1000, purpose, n)
        return data

    # ---------------- embeddings ----------------
    def embed(self, texts: list[str], model: str | None = None) -> list[list[float]]:
        model = model or self.s.embed_model
        dims = self.s.embed_dimensions
        cdir = self.cache_dir / "embeddings" / _safe(f"{model}__{dims}")
        cdir.mkdir(parents=True, exist_ok=True)
        out: list[list[float] | None] = [None] * len(texts)
        todo: list[int] = []
        for i, t in enumerate(texts):
            p = cdir / f"{sha(t)}.json"
            if p.exists():
                out[i] = json.loads(p.read_text())
            else:
                todo.append(i)
        for b in range(0, len(todo), 16):
            idx = todo[b:b + 16]
            data = self._call("embed", "/embeddings", {"model": model, "input": [texts[i] for i in idx]},
                              model, "embed", len(idx))
            items = sorted(data.get("data", []), key=lambda d: d.get("index", 0))
            if len(items) != len(idx):
                raise UpstreamModelError(model, f"expected {len(idx)} embeddings, got {len(items)}")
            for i, item in zip(idx, items):
                vec = item["embedding"]
                if dims and len(vec) > dims:   # Matryoshka-style truncation, then renormalise
                    vec = vec[:dims]
                vec = l2_normalise(vec)
                out[i] = vec
                (cdir / f"{sha(texts[i])}.json").write_text(json.dumps(vec))
        return out  # type: ignore[return-value]

    # ---------------- chat (JSON) ----------------
    def chat_json(self, model: str, system: str, user: str, *, schema: type[BaseModel] | None = None,
                  max_tokens: int = 1500, purpose: str = "chat") -> Any:
        ckey = sha(json.dumps([model, system, user, max_tokens]))
        cpath = self.cache_dir / "llm" / f"{ckey}.json"
        if cpath.exists():
            obj = json.loads(cpath.read_text(encoding="utf-8"))
            return schema.model_validate(obj) if schema else obj

        messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        last_err = ""
        for attempt in range(2):  # one retry with the validation error fed back
            payload: dict[str, Any] = {"model": model, "messages": messages, "temperature": 0,
                                       "max_tokens": max_tokens, "response_format": {"type": "json_object"}}
            if self.s.reasoning_off:
                payload["reasoning"] = {"enabled": False}
            try:
                data = self._call("chat", "/chat/completions", payload, model, purpose)
            except UpstreamModelError as e:
                if e.status == 400 and attempt == 0:   # model may not support response_format/reasoning
                    payload.pop("response_format", None)
                    payload.pop("reasoning", None)
                    data = self._call("chat", "/chat/completions", payload, model, purpose)
                else:
                    raise
            content = (data.get("choices") or [{}])[0].get("message", {}).get("content") or ""
            try:
                obj = parse_json_text(content)
                if schema:
                    validated = schema.model_validate(obj)
                    obj = validated.model_dump()
                cpath.parent.mkdir(parents=True, exist_ok=True)
                cpath.write_text(json.dumps(obj), encoding="utf-8")
                return schema.model_validate(obj) if schema else obj
            except (ValueError, ValidationError) as e:
                last_err = str(e)[:500]
                messages = messages + [{"role": "assistant", "content": content or "(empty)"},
                                       {"role": "user", "content": f"That was not valid. Error: {last_err}. "
                                                                   "Reply with ONLY the corrected JSON."}]
        raise UpstreamModelError(model, f"invalid JSON after retry: {last_err}")

    # ---------------- vision ----------------
    def vision_text(self, image_bytes: bytes, prompt: str, model: str | None = None, mime: str = "image/png") -> str:
        model = model or self.s.vision_model
        ckey = sha(model + prompt + hashlib.sha256(image_bytes).hexdigest())
        cpath = self.cache_dir / "llm" / f"{ckey}.txt"
        if cpath.exists():
            return cpath.read_text(encoding="utf-8")
        b64 = base64.b64encode(image_bytes).decode()
        payload: dict[str, Any] = {"model": model, "temperature": 0, "max_tokens": 4000, "messages": [
            {"role": "user", "content": [{"type": "text", "text": prompt},
                                         {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}}]}]}
        if self.s.reasoning_off:
            payload["reasoning"] = {"enabled": False}
        data = self._call("vision", "/chat/completions", payload, model, "ocr")
        text = (data.get("choices") or [{}])[0].get("message", {}).get("content") or ""
        if not text.strip():
            raise UpstreamModelError(model, "empty OCR response (reasoning may have used the token budget)")
        cpath.parent.mkdir(parents=True, exist_ok=True)
        cpath.write_text(text, encoding="utf-8")
        return text


_client: ModelClient | None = None


def get_client() -> ModelClient:
    global _client
    if _client is None:
        _client = OpenRouterClient()
    return _client


def set_client(client: ModelClient | None) -> None:
    """Swap the client (tests inject a fake; None resets)."""
    global _client
    _client = client
