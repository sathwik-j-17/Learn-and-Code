from collections.abc import Sequence

from app.domain.entities import FeedItem, RankedDiscovery, RawItemRecord
from app.domain.enums import section_for
from app.domain.ports import DiscoveryRepository, Ranker, RawItemRepository
from app.domain.text import make_snippet

# How many recent raw items to consider before ranking (keeps the query bounded).
FEED_WINDOW = 300


def to_feed_item(raw: RawItemRecord, rank_score: float) -> FeedItem:
    return FeedItem(
        raw=raw,
        rank_score=rank_score,
        snippet=make_snippet(raw.extracted_content),
        section=section_for(raw.source_type).value,
    )


def is_cache_valid(
    discovery: RankedDiscovery | None, raw: RawItemRecord, prompt_version: str
) -> bool:
    """A cached summary is reused until the source text or the prompt version changes."""
    return (
        discovery is not None
        and discovery.content_hash == raw.content_hash
        and discovery.prompt_version == prompt_version
    )


class ListFeed:
    """Ranked raw items. Never calls an LLM."""

    def __init__(self, raw_items: RawItemRepository, ranker: Ranker) -> None:
        self._raw_items = raw_items
        self._ranker = ranker

    async def execute(
        self,
        limit: int = 20,
        section: str | None = None,
        source_type: str | None = None,
    ) -> Sequence[FeedItem]:
        items = list(await self._raw_items.list_recent(limit=max(limit * 5, FEED_WINDOW)))
        if section:
            items = [i for i in items if section_for(i.source_type).value == section]
        if source_type:
            items = [i for i in items if i.source_type.value == source_type]
        ranked = self._ranker.rank(items)
        return [to_feed_item(raw, score) for raw, score in ranked[:limit]]


class GetItem:
    """Raw item plus its cached summary, if one exists. Never generates."""

    def __init__(
        self,
        raw_items: RawItemRepository,
        discoveries: DiscoveryRepository,
        ranker: Ranker,
        prompt_version: str,
    ) -> None:
        self._raw_items = raw_items
        self._discoveries = discoveries
        self._ranker = ranker
        self._prompt_version = prompt_version

    async def execute(self, item_id: str) -> tuple[FeedItem, RankedDiscovery | None] | None:
        raw = await self._raw_items.get(item_id)
        if raw is None:
            return None
        cached = await self._discoveries.get_by_raw_item(raw.id)
        summary = cached if is_cache_valid(cached, raw, self._prompt_version) else None
        return to_feed_item(raw, self._ranker.score(raw)), summary


class GetDiscovery:
    def __init__(self, discoveries: DiscoveryRepository) -> None:
        self._discoveries = discoveries

    async def execute(self, discovery_id: str) -> RankedDiscovery | None:
        return await self._discoveries.get(discovery_id)
