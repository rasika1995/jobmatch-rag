"""Registry: source name -> connector class."""
from .base import JobSource, UpstreamSourceError, BudgetExceeded, is_linkedin_url  # noqa: F401
from .dataset import DatasetSource
from .jsearch import JSearchSource
from .manual import ManualSource
from .serpapi_jobs import SerpApiJobsSource

REGISTRY = {
    "dataset": DatasetSource,
    "jsearch": JSearchSource,
    "serpapi": SerpApiJobsSource,
    "manual": ManualSource,
}


def get_source(name: str, settings=None):
    if name not in REGISTRY:
        raise KeyError(f"unknown job source '{name}'. Known: {', '.join(REGISTRY)}")
    return REGISTRY[name](settings)
