from dataclasses import dataclass

from app.adapters.collectors import build_stub_collectors
from app.adapters.llm import build_llm_client
from app.adapters.persistence import MongoDiscoveryRepository, MongoRawItemRepository
from app.adapters.ranking import CompositeRanker
from app.application.ingest import RunIngest
from app.application.list_feed import GetDiscovery, ListFeed
from app.core.settings import Settings, get_settings
from app.domain.ports import (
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

    def run_ingest(self) -> RunIngest:
        return RunIngest(
            collectors=self.collectors,
            raw_items=self.raw_items,
            discoveries=self.discoveries,
            llm=self.llm,
            ranker=self.ranker,
        )

    def list_feed(self) -> ListFeed:
        return ListFeed(discoveries=self.discoveries, ranker=self.ranker)

    def get_discovery(self) -> GetDiscovery:
        return GetDiscovery(discoveries=self.discoveries)


def build_container(settings: Settings | None = None) -> AppContainer:
    cfg = settings or get_settings()
    return AppContainer(
        settings=cfg,
        collectors=build_stub_collectors(),
        raw_items=MongoRawItemRepository(),
        discoveries=MongoDiscoveryRepository(),
        llm=build_llm_client(cfg),
        ranker=CompositeRanker(),
    )
