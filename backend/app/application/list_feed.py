from collections.abc import Collection, Sequence

from app.adapters.ranking.composite import PersonalRanker
from app.domain.card import card_tags_for, read_minutes_for, tldr_for
from app.domain.entities import FeedItem, RankedDiscovery, RawItemRecord
from app.domain.enums import kind_for, section_for
from app.domain.ports import DiscoveryRepository, FeedbackRepository, Ranker, RawItemRepository
from app.domain.text import make_snippet

# How many recent raw items to consider before ranking (keeps the query bounded).
FEED_WINDOW = 300


def to_feed_item(raw: RawItemRecord, rank_score: float) -> FeedItem:
    kind = kind_for(raw.source_type)
    return FeedItem(
        raw=raw,
        rank_score=rank_score,
        snippet=make_snippet(raw.extracted_content),
        section=section_for(raw.source_type).value,
        kind=kind.value,
        tldr=tldr_for(raw, kind),
        read_minutes=read_minutes_for(raw),
        card_tags=card_tags_for(raw, kind),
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


def diversify(
    ranked: Sequence[tuple[RawItemRecord, float]], limit: int, max_per_source: int
) -> list[tuple[RawItemRecord, float]]:
    """Keep rank order but cap items per source so one busy source can't fill the feed.

    If the cap leaves the feed short, the best remaining items backfill it.
    """
    if max_per_source <= 0:
        return list(ranked[:limit])
    picked: list[tuple[RawItemRecord, float]] = []
    overflow: list[tuple[RawItemRecord, float]] = []
    per_source: dict[str, int] = {}
    for pair in ranked:
        key = pair[0].source_type.value
        if per_source.get(key, 0) < max_per_source:
            picked.append(pair)
            per_source[key] = per_source.get(key, 0) + 1
        else:
            overflow.append(pair)
        if len(picked) >= limit:
            break
    if len(picked) < limit:
        picked.extend(overflow[: limit - len(picked)])
        picked.sort(key=lambda p: p[1], reverse=True)
    return picked


class ListFeed:
    """Ranked raw items. Never calls an LLM."""

    def __init__(
        self,
        raw_items: RawItemRepository,
        ranker: Ranker,
        max_per_source: int = 0,
        feedback: FeedbackRepository | None = None,
    ) -> None:
        self._raw_items = raw_items
        self._ranker = ranker
        self._max_per_source = max_per_source
        self._feedback = feedback

    async def execute(
        self,
        limit: int = 20,
        section: str | None = None,
        source_type: str | None = None,
        kinds: Collection[str] | None = None,
        user_id: str | None = None,
    ) -> Sequence[FeedItem]:
        items = list(await self._raw_items.list_recent(limit=max(limit * 5, FEED_WINDOW)))
        if section:
            items = [i for i in items if section_for(i.source_type).value == section]
        if kinds:
            items = [i for i in items if kind_for(i.source_type).value in kinds]
        if source_type:
            items = [i for i in items if i.source_type.value == source_type]
        ranker = self._ranker
        if user_id and self._feedback is not None and items:
            # The reader's votes nudge scores before sorting and the per-source caps.
            votes = await self._feedback.values_for(user_id, [i.id for i in items])
            if votes:
                ranker = PersonalRanker(ranker, votes)
        ranked = diversify(ranker.rank(items), limit, self._max_per_source)
        return [to_feed_item(raw, score) for raw, score in ranked]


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
