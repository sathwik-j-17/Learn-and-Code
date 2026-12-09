from dataclasses import dataclass, field

from app.adapters.collectors import HttpxFetcher, build_collectors
from app.adapters.fetch import HttpArticleFetcher
from app.adapters.llm import UsageTracker, build_llm_client
from app.adapters.llm.prompts import PROMPT_VERSION
from app.adapters.persistence import MongoDiscoveryRepository, MongoRawItemRepository
from app.adapters.ranking import CompositeRanker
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

    def run_ingest(self) -> RunIngest:
        return RunIngest(collectors=self.collectors, raw_items=self.raw_items)

    def list_feed(self) -> ListFeed:
        return ListFeed(raw_items=self.raw_items, ranker=self.ranker)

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
            HttpxFetcher(timeout_seconds=cfg.http_timeout_seconds, max_bytes=3_000_000)
        ),
        raw_items=MongoRawItemRepository(),
        discoveries=MongoDiscoveryRepository(),
        llm=build_llm_client(cfg, usage),
        usage=usage,
        ranker=CompositeRanker(),
    )
