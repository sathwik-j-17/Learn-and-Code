import asyncio
import logging
from dataclasses import dataclass, field

from app.adapters.collectors import HttpxFetcher, build_collectors
from app.adapters.fetch import HttpArticleFetcher
from app.adapters.llm import UsageTracker, build_llm_client
from app.adapters.llm.prompts import PROMPT_VERSION
from app.adapters.persistence import MongoDiscoveryRepository, MongoRawItemRepository
from app.adapters.ranking import CompositeRanker
from app.adapters.ratelimit import SlidingWindowRateLimiter
from app.application.chat import ChatWithItem
from app.application.dto import PipelineRunResult
from app.application.ingest import RunIngest
from app.application.list_feed import GetDiscovery, GetItem, ListFeed
from app.application.locks import KeyedLocks
from app.application.summarize import SummarizeItem
from app.core.settings import Settings, get_settings
from app.domain.ports import (
    ArticleFetcher,
    Collector,
    DiscoveryRepository,
    LlmClient,
    Ranker,
    RawItemRepository,
)

logger = logging.getLogger(__name__)


class IngestAlreadyRunningError(RuntimeError):
    """A pipeline run (manual or scheduled) is already in progress."""


@dataclass
class AppContainer:
    settings: Settings
    collectors: list[Collector]
    raw_items: RawItemRepository
    discoveries: DiscoveryRepository
    llm: LlmClient
    ranker: Ranker
    fetcher: ArticleFetcher | None = None
    locks: KeyedLocks = field(default_factory=KeyedLocks)
    usage: UsageTracker = field(default_factory=UsageTracker)
    chat_limiter: SlidingWindowRateLimiter | None = None
    summary_limiter: SlidingWindowRateLimiter | None = None
    ingest_lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    def __post_init__(self) -> None:
        if self.chat_limiter is None:
            self.chat_limiter = SlidingWindowRateLimiter(
                [
                    (self.settings.chat_rate_limit_per_minute, 60),
                    (self.settings.chat_rate_limit_per_day, 86_400),
                ]
            )
        if self.summary_limiter is None:
            self.summary_limiter = SlidingWindowRateLimiter(
                [(self.settings.summary_rate_limit_per_minute, 60)]
            )

    def run_ingest(self) -> RunIngest:
        return RunIngest(collectors=self.collectors, raw_items=self.raw_items)

    async def run_ingest_exclusive(self, trigger: str) -> PipelineRunResult:
        """Run ingest unless another run is in progress (scheduler and manual share this)."""
        if self.ingest_lock.locked():
            raise IngestAlreadyRunningError("An ingest run is already in progress")
        async with self.ingest_lock:
            logger.info("ingest_start trigger=%s", trigger)
            return await self.run_ingest().execute()

    def list_feed(self) -> ListFeed:
        return ListFeed(
            raw_items=self.raw_items,
            ranker=self.ranker,
            max_per_source=self.settings.feed_max_per_source,
        )

    def get_item(self) -> GetItem:
        return GetItem(
            raw_items=self.raw_items,
            discoveries=self.discoveries,
            ranker=self.ranker,
            prompt_version=PROMPT_VERSION,
        )

    def summarize_item(self) -> SummarizeItem:
        return SummarizeItem(
            raw_items=self.raw_items,
            discoveries=self.discoveries,
            llm=self.llm,
            locks=self.locks,
            prompt_version=PROMPT_VERSION,
            fetcher=self.fetcher,
            min_extract_chars=self.settings.article_fetch_min_chars,
        )

    def chat_with_item(self) -> ChatWithItem:
        return ChatWithItem(
            raw_items=self.raw_items,
            llm=self.llm,
            fetcher=self.fetcher,
            min_extract_chars=self.settings.article_fetch_min_chars,
        )

    def get_discovery(self) -> GetDiscovery:
        return GetDiscovery(discoveries=self.discoveries)


def build_container(settings: Settings | None = None) -> AppContainer:
    cfg = settings or get_settings()
    usage = UsageTracker()
    http = HttpxFetcher(
        timeout_seconds=cfg.http_timeout_seconds,
        host_tokens={"huggingface.co": cfg.hf_token, "api.github.com": cfg.github_token},
    )
    return AppContainer(
        settings=cfg,
        collectors=build_collectors(cfg, http),
        fetcher=HttpArticleFetcher(
            HttpxFetcher(timeout_seconds=cfg.http_timeout_seconds, max_bytes=3_000_000),
            check_public=cfg.article_fetch_block_private,
        ),
        raw_items=MongoRawItemRepository(),
        discoveries=MongoDiscoveryRepository(),
        llm=build_llm_client(cfg, usage),
        usage=usage,
        ranker=CompositeRanker(),
    )
