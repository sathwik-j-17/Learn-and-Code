import re
from collections.abc import Sequence

from beanie import PydanticObjectId
from beanie.odm.operators.update.general import Inc, Set
from bson.errors import InvalidId
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from app.adapters.persistence.documents import (
    DiscoveryDocument,
    EmbeddingDocument,
    IngestRunDocument,
    LlmDailyUsageDocument,
    RawItemDocument,
)
from app.adapters.persistence.mappers import (
    discovery_doc_to_entity,
    draft_fields,
    raw_doc_to_entity,
    run_doc_to_entity,
)
from app.domain.entities import (
    DiscoveryDraft,
    IngestRunRecord,
    RankedDiscovery,
    RawItemRecord,
    utc_now,
)
from app.domain.enums import ProcessingStatus
from app.domain.errors import DuplicateItemError
from app.domain.hashing import canonicalize_url

_RAW_FIELDS = (
    "source_name",
    "source_type",
    "title",
    "url",
    "canonical_url",
    "extracted_content",
    "content_hash",
    "processing_status",
    "collected_at",
    "published_at",
    "external_id",
    "metrics",
    "tags",
    "extra",
    "full_text",
    "origin",
)


class MongoRawItemRepository:
    async def find_by_content_hash(self, content_hash: str) -> RawItemRecord | None:
        doc = await RawItemDocument.find_one(RawItemDocument.content_hash == content_hash)
        return raw_doc_to_entity(doc) if doc else None

    async def find_by_url(self, url: str) -> RawItemRecord | None:
        doc = await RawItemDocument.find_one(
            RawItemDocument.canonical_url == canonicalize_url(url)
        )
        if doc is None:
            doc = await RawItemDocument.find_one(RawItemDocument.url == url)
        return raw_doc_to_entity(doc) if doc else None

    async def save(self, item: RawItemRecord) -> RawItemRecord:
        existing = await self._get_doc(item.id) if item.id else None
        values = {name: getattr(item, name) for name in _RAW_FIELDS}
        if not values["canonical_url"]:
            values["canonical_url"] = canonicalize_url(item.url)
        if existing is None:
            doc = RawItemDocument(**values)
            try:
                await doc.insert()
            except DuplicateKeyError as exc:
                raise DuplicateItemError(str(exc)) from exc
        else:
            for name, value in values.items():
                setattr(existing, name, value)
            await existing.save()
            doc = existing
        return raw_doc_to_entity(doc)

    async def update_status(self, item_id: str, status: ProcessingStatus) -> None:
        doc = await self._get_doc(item_id)
        if doc is None:
            return
        doc.processing_status = status
        await doc.save()

    async def update_metrics(self, item_id: str, metrics: dict[str, float]) -> None:
        doc = await self._get_doc(item_id)
        if doc is None:
            return
        doc.metrics = {**doc.metrics, **metrics}
        await doc.save()

    async def set_full_text(self, item_id: str, full_text: str) -> None:
        doc = await self._get_doc(item_id)
        if doc is None:
            return
        doc.full_text = full_text
        await doc.save()

    async def set_origin(self, item_id: str, origin: str) -> None:
        doc = await self._get_doc(item_id)
        if doc is None:
            return
        doc.origin = origin
        await doc.save()

    async def get(self, item_id: str) -> RawItemRecord | None:
        doc = await self._get_doc(item_id)
        return raw_doc_to_entity(doc) if doc else None

    async def list_recent(self, limit: int) -> Sequence[RawItemRecord]:
        # Web-search results are searchable but never part of the feed pool. $ne also
        # matches documents saved before the field existed.
        docs = (
            await RawItemDocument.find({"origin": {"$ne": "web"}})
            .sort(-RawItemDocument.collected_at)
            .limit(limit)
            .to_list()
        )
        return [raw_doc_to_entity(d) for d in docs]

    async def search(self, query: str, limit: int) -> Sequence[RawItemRecord]:
        pipeline = [
            {"$match": {"$text": {"$search": query}}},
            {"$addFields": {"_score": {"$meta": "textScore"}}},
            {"$sort": {"_score": -1, "collected_at": -1}},
            {"$limit": limit},
            {"$project": {"_score": 0}},
        ]
        rows = await RawItemDocument.aggregate(pipeline).to_list()
        return [raw_doc_to_entity(RawItemDocument.model_validate(row)) for row in rows]

    async def search_partial(self, terms: Sequence[str], limit: int) -> Sequence[RawItemRecord]:
        patterns = [re.escape(t[:30]) for t in terms if len(t) >= 3][:8]
        if not patterns:
            return []
        rx = "|".join(patterns)
        docs = (
            await RawItemDocument.find(
                {
                    "$or": [
                        {"title": {"$regex": rx, "$options": "i"}},
                        {"tags": {"$regex": rx, "$options": "i"}},
                    ]
                }
            )
            .sort(-RawItemDocument.collected_at)
            .limit(limit)
            .to_list()
        )
        return [raw_doc_to_entity(d) for d in docs]

    async def _get_doc(self, item_id: str) -> RawItemDocument | None:
        object_id = _parse_object_id(item_id)
        if object_id is None:
            return None
        return await RawItemDocument.get(object_id)


class MongoDiscoveryRepository:
    async def save(self, draft: DiscoveryDraft, source_meta: RawItemRecord) -> RankedDiscovery:
        values = draft_fields(draft, source_meta)
        existing = await DiscoveryDocument.find_one(
            DiscoveryDocument.raw_item_id == draft.raw_item_id
        )
        if existing is None:
            doc = DiscoveryDocument(**values)
            try:
                await doc.insert()
            except DuplicateKeyError:
                raced = await DiscoveryDocument.find_one(
                    DiscoveryDocument.raw_item_id == draft.raw_item_id
                )
                if raced is None:
                    raise
                for name, value in values.items():
                    setattr(raced, name, value)
                await raced.save()
                doc = raced
        else:
            for name, value in values.items():
                setattr(existing, name, value)
            await existing.save()
            doc = existing
        return discovery_doc_to_entity(doc)

    async def get(self, discovery_id: str) -> RankedDiscovery | None:
        doc = await self._get_doc(discovery_id)
        return discovery_doc_to_entity(doc) if doc else None

    async def get_by_raw_item(self, raw_item_id: str) -> RankedDiscovery | None:
        doc = await DiscoveryDocument.find_one(DiscoveryDocument.raw_item_id == raw_item_id)
        return discovery_doc_to_entity(doc) if doc else None

    async def list_recent(self, limit: int) -> Sequence[RankedDiscovery]:
        docs = (
            await DiscoveryDocument.find_all()
            .sort(-DiscoveryDocument.generated_at)
            .limit(limit)
            .to_list()
        )
        return [discovery_doc_to_entity(d) for d in docs]

    async def exists_for_raw_item(self, raw_item_id: str) -> bool:
        return await self.get_by_raw_item(raw_item_id) is not None

    async def set_deep_dive(self, discovery_id: str, text: str) -> None:
        doc = await self._get_doc(discovery_id)
        if doc is not None:
            doc.deep_dive = text
            await doc.save()

    async def _get_doc(self, discovery_id: str) -> DiscoveryDocument | None:
        object_id = _parse_object_id(discovery_id)
        if object_id is None:
            return None
        return await DiscoveryDocument.get(object_id)


def _parse_object_id(value: str) -> PydanticObjectId | None:
    """Invalid ids are missing items. Connection errors must propagate."""
    try:
        return PydanticObjectId(value)
    except (InvalidId, ValueError, TypeError):
        return None


class MongoEmbeddingStore:
    async def missing(self, tag: str, window: int, limit: int) -> Sequence[RawItemRecord]:
        recent = (
            await RawItemDocument.find_all()
            .sort(-RawItemDocument.collected_at)
            .limit(window)
            .to_list()
        )
        ids = [str(d.id) for d in recent]
        have = {
            d.item_id
            for d in await EmbeddingDocument.find(
                {"tag": tag, "item_id": {"$in": ids}}
            ).to_list()
        }
        return [raw_doc_to_entity(d) for d in recent if str(d.id) not in have][:limit]

    async def save(self, tag: str, vectors: dict[str, list[float]]) -> None:
        for item_id, vector in vectors.items():
            doc = await RawItemDocument.get(PydanticObjectId(item_id))
            if doc is None:
                continue
            await EmbeddingDocument.find_one(
                EmbeddingDocument.item_id == item_id, EmbeddingDocument.tag == tag
            ).upsert(
                Set(
                    {
                        EmbeddingDocument.vector: vector,
                        EmbeddingDocument.collected_at: doc.collected_at,
                    }
                ),
                on_insert=EmbeddingDocument(
                    item_id=item_id, tag=tag, vector=vector, collected_at=doc.collected_at
                ),
            )

    async def load(self, tag: str, limit: int) -> list[tuple[str, list[float]]]:
        docs = (
            await EmbeddingDocument.find(EmbeddingDocument.tag == tag)
            .sort(-EmbeddingDocument.collected_at)
            .limit(limit)
            .to_list()
        )
        return [(d.item_id, list(d.vector)) for d in docs]


class MongoIngestRunRepository:
    async def save(self, run: IngestRunRecord) -> None:
        await IngestRunDocument(
            run_id=run.id,
            trigger=run.trigger,
            started_at=run.started_at,
            finished_at=run.finished_at,
            duration_ms=run.duration_ms,
            ok=run.ok,
            total_created=run.total_created,
            forced=run.forced,
            sources=run.sources,
        ).insert()

    async def list_recent(self, limit: int) -> Sequence[IngestRunRecord]:
        docs = (
            await IngestRunDocument.find_all()
            .sort(-IngestRunDocument.started_at)
            .limit(limit)
            .to_list()
        )
        return [run_doc_to_entity(d) for d in docs]


class MongoTokenLedger:
    """Daily LLM token counter for DailyTokenBudget (one small document per day)."""

    async def used(self, day: str) -> int:
        doc = await LlmDailyUsageDocument.find_one(LlmDailyUsageDocument.day == day)
        return doc.tokens if doc else 0

    async def add(self, day: str, tokens: int) -> None:
        await LlmDailyUsageDocument.find_one(LlmDailyUsageDocument.day == day).upsert(
            Inc({LlmDailyUsageDocument.tokens: tokens}),
            on_insert=LlmDailyUsageDocument(day=day, tokens=max(0, tokens), created_at=utc_now()),
        )
        if tokens < 0:
            doc = await LlmDailyUsageDocument.find_one(LlmDailyUsageDocument.day == day)
            if doc is not None and doc.tokens < 0:
                doc.tokens = 0
                await doc.save()

    async def try_reserve(self, day: str, estimate: int, cap: int) -> bool:
        estimate = max(0, estimate)
        collection = LlmDailyUsageDocument.get_pymongo_collection()
        await collection.update_one(
            {"day": day},
            {"$setOnInsert": {"day": day, "tokens": 0, "created_at": utc_now()}},
            upsert=True,
        )
        updated = await collection.find_one_and_update(
            {"day": day, "tokens": {"$lte": cap - estimate}},
            {"$inc": {"tokens": estimate}},
            return_document=ReturnDocument.AFTER,
        )
        return updated is not None
