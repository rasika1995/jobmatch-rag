"""Single source of truth for configuration. Nothing else reads the environment."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

RAG_DIR = Path(__file__).resolve().parents[1]          # jobmatch-rag/rag
DATA_DIR = RAG_DIR / "data"
RESOURCES_DIR = RAG_DIR / "resources"


class ConfigError(RuntimeError):
    """Configuration problem (missing key, bad value). Distinct from upstream errors."""


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=str(RAG_DIR / ".env"), env_file_encoding="utf-8", extra="ignore")

    # OpenRouter
    openrouter_api_key: str = ""
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    embed_model: str = "nvidia/nemotron-3.5-embed-1b:free"
    embed_dimensions: int | None = 1024
    extract_model: str = "nvidia/nemotron-3-ultra-550b-a55b:free"
    rerank_model: str = "nvidia/nemotron-3-ultra-550b-a55b:free"
    explain_model: str = "nvidia/nemotron-3.5-lightning:free"
    summary_model: str = "nvidia/nemotron-3-ultra-550b-a55b:free"
    vision_model: str = "nvidia/nemotron-3.5-super-vl:free"
    summary_enabled: bool = True
    summary_top_k: int = 10
    requests_per_minute: int = 20
    reasoning_off: bool = True

    # Job sources
    job_sources: str = "dataset,manual"
    jsearch_api_key: str = ""
    serpapi_api_key: str = ""
    source_monthly_budget_jsearch: int = 150
    source_monthly_budget_serpapi: int = 80

    # Retrieval / freshness
    vector_backend: str = "memory"          # memory | qdrant
    qdrant_url: str = "http://localhost:6333"
    qdrant_collection: str = "jobs_v1"
    hybrid_alpha: float = 0.6
    min_match_score: float = 0.45
    freshness_days: int = 30
    stale_index_hours: int = 24
    results_per_company: int = 3

    # Service
    cors_origins: str = "http://localhost:3000"
    admin_token: str = "change-me"

    # Paths (overridable in tests)
    data_dir: Path = DATA_DIR
    resources_dir: Path = RESOURCES_DIR

    @property
    def sources_list(self) -> list[str]:
        return [s.strip() for s in self.job_sources.split(",") if s.strip()]

    @property
    def cors_list(self) -> list[str]:
        return [s.strip() for s in self.cors_origins.split(",") if s.strip()]

    def require_key(self) -> str:
        key = (self.openrouter_api_key or "").strip().strip('"').strip("'")
        if not key:
            raise ConfigError(
                "OPENROUTER_API_KEY is missing. Copy rag/.env.example to rag/.env and set it "
                "(create a key at https://openrouter.ai/keys)."
            )
        return key

    def budget_for(self, source: str) -> int | None:
        return {"jsearch": self.source_monthly_budget_jsearch,
                "serpapi": self.source_monthly_budget_serpapi}.get(source)


@lru_cache
def get_settings() -> Settings:
    return Settings()
