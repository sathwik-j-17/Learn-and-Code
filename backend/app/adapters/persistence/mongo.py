from collections.abc import Sequence

from beanie import PydanticObjectId

from app.adapters.persistence.documents import DiscoveryDocument, RawItemDocument
from app.adapters.persistence.mappers import discovery_doc_to_entity, raw_doc_to_entity
from app.domain.entities import DiscoveryDraft, RankedDiscovery, RawItemRecord
from app.domain.enums import ProcessingStatus


class MongoRawItemRepository:
    async def find_by_content_hash(self, content_hash: str) -> RawItemRecord | None:
        doc = await RawItemDocument.find_one(RawItemDocument.content_hash == content_hash)
        return raw_doc_to_entity(doc) if doc else None

    async def find_by_url(self, url: str) -> RawItemRecord | None:
        doc = await RawItemDocument.find_one(RawItemDocument.url == url)
        return raw_doc_to_entity(doc) if doc else None

    async def save(self, item: RawItemRecord) -> RawItemRecord:
        existing = None
        if item.id:
            existing = await self._get_doc(item.id)
        if existing is None:
            doc = RawItemDocument(
                source_name=item.source_name,
                source_type=item.source_type,
                title=item.title,
                url=item.url,
                extracted_content=item.extracted_content,
                content_hash=item.content_hash,
                processing_status=item.processing_status,
                collected_at=item.collected_at,
                published_at=item.published_at,
                external_id=item.external_id,
            )
            await doc.insert()
        else:
            existing.source_name = item.source_name
            existing.source_type = item.source_type
            existing.title = item.title
            existing.url = item.url
            existing.extracted_content = item.extracted_content
            existing.content_hash = item.content_hash
            existing.processing_status = item.processing_status
            existing.collected_at = item.collected_at
            existing.published_at = item.published_at
            existing.external_id = item.external_id
            await existing.save()
            doc = existing
        return raw_doc_to_entity(doc)

    async def update_status(self, item_id: str, status: ProcessingStatus) -> None:
        doc = await self._get_doc(item_id)
        if doc is None:
            return
        doc.processing_status = status
        await doc.save()

    async def get(self, item_id: str) -> RawItemRecord | None:
        doc = await self._get_doc(item_id)
        return raw_doc_to_entity(doc) if doc else None

    async def _get_doc(self, item_id: str) -> RawItemDocument | None:
        try:
            object_id = PydanticObjectId(item_id)
        except Exception:
            return None
        try:
            return await RawItemDocument.get(object_id)
        except Exception:
            return None


class MongoDiscoveryRepository:
    async def save(self, draft: DiscoveryDraft, source_meta: RawItemRecord) -> RankedDiscovery:
        expl = draft.explanation
        existing = await DiscoveryDocument.find_one(
            DiscoveryDocument.raw_item_id == draft.raw_item_id
        )
        if existing is None:
            doc = DiscoveryDocument(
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
                source_links=draft.source_links,
                model=expl.model,
                prompt_version=expl.prompt_version,
                generated_at=draft.generated_at,
                published_at=source_meta.published_at,
            )
            await doc.insert()
        else:
            existing.title = expl.title
            existing.summary_30s = expl.summary_30s
            existing.problem = expl.problem
            existing.how_it_works = expl.how_it_works
            existing.why_it_matters = expl.why_it_matters
            existing.who_should_care = expl.who_should_care
            existing.category = expl.category.value
            existing.deep_dive = expl.deep_dive
            existing.uncertainty_notes = expl.uncertainty_notes
            existing.relevance_score = expl.relevance_score
            existing.rank_score = draft.rank_score
            existing.source_name = source_meta.source_name
            existing.source_type = source_meta.source_type.value
            existing.source_url = source_meta.url
            existing.source_links = draft.source_links
            existing.model = expl.model
            existing.prompt_version = expl.prompt_version
            existing.generated_at = draft.generated_at
            existing.published_at = source_meta.published_at
            await existing.save()
            doc = existing
        return discovery_doc_to_entity(doc)

    async def get(self, discovery_id: str) -> RankedDiscovery | None:
        doc = await self._get_doc(discovery_id)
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
        doc = await DiscoveryDocument.find_one(DiscoveryDocument.raw_item_id == raw_item_id)
        return doc is not None

    async def _get_doc(self, discovery_id: str) -> DiscoveryDocument | None:
        try:
            object_id = PydanticObjectId(discovery_id)
        except Exception:
            return None
        try:
            return await DiscoveryDocument.get(object_id)
        except Exception:
            return None
