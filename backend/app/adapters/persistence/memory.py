from collections.abc import Sequence

from app.domain.entities import DiscoveryDraft, RankedDiscovery, RawItemRecord
from app.domain.enums import ProcessingStatus


class InMemoryRawItemRepository:
    def __init__(self) -> None:
        self._items: dict[str, RawItemRecord] = {}

    async def find_by_content_hash(self, content_hash: str) -> RawItemRecord | None:
        for item in self._items.values():
            if item.content_hash == content_hash:
                return item
        return None

    async def find_by_url(self, url: str) -> RawItemRecord | None:
        for item in self._items.values():
            if item.url == url:
                return item
        return None

    async def save(self, item: RawItemRecord) -> RawItemRecord:
        self._items[item.id] = item
        return item

    async def update_status(self, item_id: str, status: ProcessingStatus) -> None:
        item = self._items.get(item_id)
        if item is None:
            return
        item.processing_status = status

    async def get(self, item_id: str) -> RawItemRecord | None:
        return self._items.get(item_id)


class InMemoryDiscoveryRepository:
    def __init__(self) -> None:
        self._items: dict[str, RankedDiscovery] = {}

    async def save(self, draft: DiscoveryDraft, source_meta: RawItemRecord) -> RankedDiscovery:
        expl = draft.explanation
        entity = RankedDiscovery(
            id=draft.id,
            raw_item_id=draft.raw_item_id,
            title=expl.title,
            summary_30s=expl.summary_30s,
            problem=expl.problem,
            how_it_works=expl.how_it_works,
            why_it_matters=expl.why_it_matters,
            who_should_care=expl.who_should_care,
            category=expl.category.value,
            deep_dive=expl.deep_dive,
            uncertainty_notes=expl.uncertainty_notes,
            relevance_score=expl.relevance_score,
            rank_score=draft.rank_score,
            source_name=source_meta.source_name,
            source_type=source_meta.source_type.value,
            source_url=source_meta.url,
            source_links=list(draft.source_links),
            model=expl.model,
            prompt_version=expl.prompt_version,
            generated_at=draft.generated_at,
            published_at=source_meta.published_at,
        )
        self._items[entity.id] = entity
        return entity

    async def get(self, discovery_id: str) -> RankedDiscovery | None:
        return self._items.get(discovery_id)

    async def list_recent(self, limit: int) -> Sequence[RankedDiscovery]:
        items = sorted(self._items.values(), key=lambda d: d.generated_at, reverse=True)
        return items[:limit]

    async def exists_for_raw_item(self, raw_item_id: str) -> bool:
        return any(d.raw_item_id == raw_item_id for d in self._items.values())
