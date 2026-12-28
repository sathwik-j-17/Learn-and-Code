from collections.abc import Sequence
from dataclasses import replace

from app.adapters.persistence.mappers import draft_fields
from app.domain.entities import DiscoveryDraft, IngestRunRecord, RankedDiscovery, RawItemRecord
from app.domain.enums import ItemKind, ProcessingStatus, kind_for
from app.domain.hashing import canonicalize_url
from app.domain.text import tokenize


class InMemoryRawItemRepository:
    def __init__(self) -> None:
        self._items: dict[str, RawItemRecord] = {}

    async def find_by_content_hash(self, content_hash: str) -> RawItemRecord | None:
        for item in self._items.values():
            if item.content_hash == content_hash:
                return item
        return None

    async def find_by_url(self, url: str) -> RawItemRecord | None:
        canonical = canonicalize_url(url)
        for item in self._items.values():
            if item.url == url or (item.canonical_url or canonicalize_url(item.url)) == canonical:
                return item
        return None

    async def find_by_arxiv_id(self, arxiv_id: str) -> RawItemRecord | None:
        urls = {
            canonicalize_url(f"https://arxiv.org/abs/{arxiv_id}"),
            canonicalize_url(f"https://huggingface.co/papers/{arxiv_id}"),
        }
        found = [
            item
            for item in self._items.values()
            if kind_for(item.source_type) == ItemKind.PAPER
            and (
                item.extra.get("arxiv_id") == arxiv_id
                or item.external_id == arxiv_id
                or (item.canonical_url or canonicalize_url(item.url)) in urls
            )
        ]
        found.sort(key=lambda i: i.origin == "web")
        return found[0] if found else None

    async def save(self, item: RawItemRecord) -> RawItemRecord:
        self._items[item.id] = item
        return item

    async def update_status(self, item_id: str, status: ProcessingStatus) -> None:
        item = self._items.get(item_id)
        if item is not None:
            item.processing_status = status

    async def update_metrics(self, item_id: str, metrics: dict[str, float]) -> None:
        item = self._items.get(item_id)
        if item is not None:
            item.metrics = {**item.metrics, **metrics}

    async def set_full_text(self, item_id: str, full_text: str) -> None:
        item = self._items.get(item_id)
        if item is not None:
            item.full_text = full_text

    async def set_origin(self, item_id: str, origin: str) -> None:
        item = self._items.get(item_id)
        if item is not None:
            item.origin = origin

    async def get(self, item_id: str) -> RawItemRecord | None:
        return self._items.get(item_id)

    async def get_many(self, item_ids: Sequence[str]) -> Sequence[RawItemRecord]:
        return [self._items[i] for i in dict.fromkeys(item_ids) if i in self._items]

    async def list_recent(self, limit: int) -> Sequence[RawItemRecord]:
        items = sorted(
            (i for i in self._items.values() if i.origin != "web"),
            key=lambda i: i.published_at or i.collected_at,
            reverse=True,
        )
        return items[:limit]

    async def search(self, query: str, limit: int) -> Sequence[RawItemRecord]:
        terms = set(tokenize(query))
        scored = []
        for item in self._items.values():
            fields = (
                (item.title, 10),
                (item.extra.get("keywords", "").replace(",", " "), 6),
                (" ".join(item.tags), 4),
                (item.extracted_content, 1),
            )
            score = sum(w * len(terms & set(tokenize(text))) for text, w in fields)
            if score:
                scored.append((score, item.published_at or item.collected_at, item))
        scored.sort(key=lambda t: (t[0], t[1]), reverse=True)
        return [item for _, _, item in scored[:limit]]


    async def search_partial(self, terms: Sequence[str], limit: int) -> Sequence[RawItemRecord]:
        wanted = [t.lower() for t in terms if t]
        found = [
            item
            for item in self._items.values()
            if any(t in f"{item.title} {' '.join(item.tags)}".lower() for t in wanted)
        ]
        found.sort(key=lambda i: i.collected_at, reverse=True)
        return found[:limit]


class InMemoryDiscoveryRepository:
    def __init__(self) -> None:
        self._items: dict[str, RankedDiscovery] = {}

    async def save(self, draft: DiscoveryDraft, source_meta: RawItemRecord) -> RankedDiscovery:
        existing = await self.get_by_raw_item(draft.raw_item_id)
        entity = RankedDiscovery(id=draft.id, **draft_fields(draft, source_meta))
        if existing is not None:
            entity = replace(entity, id=existing.id)
        self._items[entity.id] = entity
        return entity

    async def get(self, discovery_id: str) -> RankedDiscovery | None:
        return self._items.get(discovery_id)

    async def get_by_raw_item(self, raw_item_id: str) -> RankedDiscovery | None:
        for item in self._items.values():
            if item.raw_item_id == raw_item_id:
                return item
        return None

    async def list_recent(self, limit: int) -> Sequence[RankedDiscovery]:
        items = sorted(self._items.values(), key=lambda d: d.generated_at, reverse=True)
        return items[:limit]

    async def exists_for_raw_item(self, raw_item_id: str) -> bool:
        return await self.get_by_raw_item(raw_item_id) is not None

    async def set_deep_dive(self, discovery_id: str, text: str) -> None:
        existing = self._items.get(discovery_id)
        if existing is not None:
            self._items[discovery_id] = replace(existing, deep_dive=text)


class InMemoryEmbeddingStore:
    def __init__(self, raw_items: "InMemoryRawItemRepository") -> None:
        self._raw_items = raw_items
        self._vectors: dict[tuple[str, str], list[float]] = {}

    async def missing(self, tag: str, window: int, limit: int) -> Sequence[RawItemRecord]:
        recent = await self._raw_items.list_recent(window)
        return [i for i in recent if (tag, i.id) not in self._vectors][:limit]

    async def save(self, tag: str, vectors: dict[str, list[float]]) -> None:
        for item_id, vector in vectors.items():
            self._vectors[(tag, item_id)] = vector

    async def load(self, tag: str, limit: int) -> list[tuple[str, list[float]]]:
        recent = await self._raw_items.list_recent(limit)
        return [(i.id, self._vectors[(tag, i.id)]) for i in recent if (tag, i.id) in self._vectors]


class InMemoryIngestRunRepository:
    def __init__(self) -> None:
        self._runs: list[IngestRunRecord] = []

    async def save(self, run: IngestRunRecord) -> None:
        self._runs.append(run)

    async def list_recent(self, limit: int) -> Sequence[IngestRunRecord]:
        # started_at can collide within one clock tick; later inserts are newer.
        newest_first = sorted(
            enumerate(self._runs),
            key=lambda pair: (pair[1].started_at, pair[0]),
            reverse=True,
        )
        return [run for _, run in newest_first[:limit]]
