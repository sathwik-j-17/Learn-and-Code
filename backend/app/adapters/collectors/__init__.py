"""Source collectors: live adapters (default) and offline stubs (tests / no network)."""

import logging

from app.adapters.collectors.arxiv import ArxivCollector
from app.adapters.collectors.github_search import GitHubSearchCollector
from app.adapters.collectors.hacker_news import HackerNewsCollector, HackerNewsStubCollector
from app.adapters.collectors.http import HttpFetcher, HttpxFetcher
from app.adapters.collectors.hugging_face import (
    HfDailyPapersCollector,
    HfTrendingCollector,
    build_hf_blog_collector,
)
from app.adapters.collectors.lab_feeds import LAB_FEEDS, build_lab_feed_collector
from app.adapters.collectors.rss import RssCollector
from app.adapters.collectors.stubs.anthropic import AnthropicStubCollector
from app.adapters.collectors.stubs.github import GitHubTrendingStubCollector
from app.adapters.collectors.stubs.openai_blog import OpenAIBlogStubCollector
from app.core.settings import Settings
from app.domain.ports import Collector

logger = logging.getLogger(__name__)

__all__ = [
    "AnthropicStubCollector",
    "ArxivCollector",
    "GitHubSearchCollector",
    "GitHubTrendingStubCollector",
    "HackerNewsCollector",
    "HackerNewsStubCollector",
    "HfDailyPapersCollector",
    "HfTrendingCollector",
    "HttpxFetcher",
    "LIVE_SOURCES",
    "OpenAIBlogStubCollector",
    "RssCollector",
    "build_collectors",
    "build_live_collectors",
    "build_stub_collectors",
]

# Order follows the plan's collector priority.
LIVE_SOURCES: tuple[str, ...] = (
    "hf_daily_papers",
    "hf_blog",
    "openai_news",
    "hacker_news",
    "arxiv",
    "github_search",
    "deepmind_blog",
    "google_research_blog",
    "meta_engineering",
    "nvidia_blog",
    "microsoft_research_blog",
    "aws_ml_blog",
    "bair_blog",
    "simon_willison_blog",
    "hf_trending_models",
    "hf_trending_datasets",
    "hf_trending_spaces",
)


def build_stub_collectors() -> list:
    return [
        GitHubTrendingStubCollector(),
        OpenAIBlogStubCollector(),
        AnthropicStubCollector(),
        HackerNewsStubCollector(),
    ]


def _csv(value: str) -> list[str]:
    return [v.strip() for v in value.split(",") if v.strip()]


def build_live_collectors(
    settings: Settings, http: HttpFetcher | None = None
) -> list[Collector]:
    http = http or HttpxFetcher(
        timeout_seconds=settings.http_timeout_seconds,
        host_tokens={
            "huggingface.co": settings.hf_token,
            "api.github.com": settings.github_token,
        },
    )
    limit = settings.source_item_limit
    enabled = _csv(settings.enabled_sources) or list(LIVE_SOURCES)
    unknown = [name for name in enabled if name not in LIVE_SOURCES]
    if unknown:
        logger.warning("Ignoring unknown ENABLED_SOURCES entries: %s", ", ".join(unknown))

    factories = {
        "hf_daily_papers": lambda: HfDailyPapersCollector(http, limit=limit),
        "hf_blog": lambda: build_hf_blog_collector(http, limit=limit),
        "hacker_news": lambda: HackerNewsCollector(
            http,
            queries=_csv(settings.hn_queries),
            min_points=settings.hn_min_points,
            lookback_hours=settings.hn_lookback_hours,
            limit=limit,
        ),
        "arxiv": lambda: ArxivCollector(
            http, categories=_csv(settings.arxiv_categories), limit=limit
        ),
        "github_search": lambda: GitHubSearchCollector(
            http,
            topics=_csv(settings.github_search_topics),
            lookback_days=settings.github_lookback_days,
            min_stars=settings.github_min_stars,
            limit=limit,
        ),
        "hf_trending_models": lambda: HfTrendingCollector(http, "models", limit=limit),
        "hf_trending_datasets": lambda: HfTrendingCollector(http, "datasets", limit=limit),
        "hf_trending_spaces": lambda: HfTrendingCollector(http, "spaces", limit=limit),
    }
    for name in LAB_FEEDS:
        factories[name] = lambda name=name: build_lab_feed_collector(name, http, limit=limit)

    return [factories[name]() for name in LIVE_SOURCES if name in enabled]


def build_collectors(
    settings: Settings, http: HttpFetcher | None = None
) -> list[Collector]:
    """``COLLECTOR_MODE=live`` (default) uses real sources; ``stub`` uses offline fixtures."""
    if settings.collector_mode == "stub":
        return build_stub_collectors()
    return build_live_collectors(settings, http)
