from collections.abc import Sequence
from typing import Protocol

from app.domain.entities import (
    CollectedItem,
    DiscoveryDraft,
    ExplanationResult,
    RankedDiscovery,
    RawItemRecord,
)
from app.domain.enums import ProcessingStatus


class Collector(Protocol):
    """Fetches candidate items from a single source."""

    name: str

    async def collect(self) -> Sequence[CollectedItem]:
        ...


class LlmClient(Protocol):
    """Produces grounded structured explanations from source text."""

    async def explain(self, item: CollectedItem | RawItemRecord) -> ExplanationResult:
        ...


class RawItemRepository(Protocol):
    async def find_by_content_hash(self, content_hash: str) -> RawItemRecord | None:
        ...

    async def find_by_url(self, url: str) -> RawItemRecord | None:
        ...

    async def save(self, item: RawItemRecord) -> RawItemRecord:
        ...

    async def update_status(self, item_id: str, status: ProcessingStatus) -> None:
        ...

    async def get(self, item_id: str) -> RawItemRecord | None:
        ...


class DiscoveryRepository(Protocol):
    async def save(self, draft: DiscoveryDraft, source_meta: RawItemRecord) -> RankedDiscovery:
        ...

    async def get(self, discovery_id: str) -> RankedDiscovery | None:
        ...

    async def list_recent(self, limit: int) -> Sequence[RankedDiscovery]:
        ...

    async def exists_for_raw_item(self, raw_item_id: str) -> bool:
        ...


class Ranker(Protocol):
    def score(self, discovery: RankedDiscovery) -> float:
        ...

    def rank(self, discoveries: Sequence[RankedDiscovery]) -> list[RankedDiscovery]:
        ...
