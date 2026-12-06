import logging
from collections.abc import Sequence
from uuid import uuid4

from app.application.dto import PipelineRunResult, SourceRunResult
from app.domain.entities import DiscoveryDraft, RankedDiscovery, RawItemRecord, utc_now
from app.domain.enums import ProcessingStatus
from app.domain.hashing import content_hash
from app.domain.ports import (
    Collector,
    DiscoveryRepository,
    LlmClient,
    Ranker,
    RawItemRepository,
)

logger = logging.getLogger(__name__)


class RunIngest:
    """Collect → dedupe → explain → persist → attach rank score."""

    def __init__(
        self,
        collectors: Sequence[Collector],
        raw_items: RawItemRepository,
        discoveries: DiscoveryRepository,
        llm: LlmClient,
        ranker: Ranker,
    ) -> None:
        self._collectors = collectors
        self._raw_items = raw_items
        self._discoveries = discoveries
        self._llm = llm
        self._ranker = ranker

    async def execute(self) -> PipelineRunResult:
        result = PipelineRunResult()
        for collector in self._collectors:
            source_result = await self._run_source(collector)
            result.sources.append(source_result)
            result.total_explained += source_result.explained
        return result

    async def _run_source(self, collector: Collector) -> SourceRunResult:
        source_result = SourceRunResult(source_name=collector.name)
        try:
            items = await collector.collect()
        except Exception as exc:  # noqa: BLE001 — isolate source failures
            logger.exception("Collector %s failed", collector.name)
            source_result.errors.append(str(exc))
            return source_result

        source_result.collected = len(items)
        for item in items:
            raw: RawItemRecord | None = None
            try:
                digest = item.content_hash or content_hash(
                    item.url, item.title, item.extracted_content
                )
                existing = await self._raw_items.find_by_content_hash(digest)
                if existing is None:
                    existing = await self._raw_items.find_by_url(item.url)

                if existing is not None:
                    source_result.duplicates += 1
                    if await self._discoveries.exists_for_raw_item(existing.id):
                        continue
                    raw = existing
                else:
                    raw = RawItemRecord(
                        id=str(uuid4()),
                        source_name=item.source_name,
                        source_type=item.source_type,
                        title=item.title,
                        url=item.url,
                        extracted_content=item.extracted_content,
                        content_hash=digest,
                        processing_status=ProcessingStatus.COLLECTED,
                        collected_at=utc_now(),
                        published_at=item.published_at,
                        external_id=item.external_id,
                    )
                    raw = await self._raw_items.save(raw)
                    source_result.created += 1

                explanation = await self._llm.explain(raw)
                draft = DiscoveryDraft(
                    raw_item_id=raw.id,
                    explanation=explanation,
                    source_links=[raw.url],
                )
                provisional = RankedDiscovery(
                    id=draft.id,
                    raw_item_id=raw.id,
                    title=explanation.title,
                    summary_30s=explanation.summary_30s,
                    problem=explanation.problem,
                    how_it_works=explanation.how_it_works,
                    why_it_matters=explanation.why_it_matters,
                    who_should_care=explanation.who_should_care,
                    category=explanation.category.value,
                    deep_dive=explanation.deep_dive,
                    uncertainty_notes=explanation.uncertainty_notes,
                    relevance_score=explanation.relevance_score,
                    rank_score=0.0,
                    source_name=raw.source_name,
                    source_type=raw.source_type.value,
                    source_url=raw.url,
                    source_links=draft.source_links,
                    model=explanation.model,
                    prompt_version=explanation.prompt_version,
                    generated_at=draft.generated_at,
                    published_at=raw.published_at,
                )
                draft.rank_score = self._ranker.score(provisional)
                await self._discoveries.save(draft, raw)
                await self._raw_items.update_status(raw.id, ProcessingStatus.EXPLAINED)
                source_result.explained += 1
            except Exception as exc:  # noqa: BLE001
                logger.exception("Failed processing item from %s", collector.name)
                source_result.failed += 1
                source_result.errors.append(f"{item.title}: {exc}")
                if raw is not None:
                    await self._raw_items.update_status(raw.id, ProcessingStatus.FAILED)

        return source_result
