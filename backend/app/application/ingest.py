import logging
import time
from collections.abc import Collection, Sequence
from uuid import uuid4

from app.application.dto import PipelineRunResult, SourceRunResult
from app.domain.entities import CollectedItem, RawItemRecord, utc_now
from app.domain.enums import ProcessingStatus
from app.domain.errors import DuplicateItemError
from app.domain.hashing import canonicalize_url, content_hash, is_http_url
from app.domain.metadata import with_keywords
from app.domain.ports import Collector, RawItemRepository

logger = logging.getLogger(__name__)


class RunIngest:
    """Collect → normalise → dedupe (hash + canonical URL) → persist raw items.

    No LLM is called here: summaries are generated lazily when a reader opens an
    item (see ``SummarizeItem``). Each collector is isolated, so one failing source
    never aborts the run.
    """

    def __init__(
        self,
        collectors: Sequence[Collector],
        raw_items: RawItemRepository,
    ) -> None:
        self._collectors = collectors
        self._raw_items = raw_items

    async def execute(self, due: Collection[str] | None = None) -> PipelineRunResult:
        """Run every collector, or only those named in `due` (the others are reported as
        `not_due`). `due=None` means all of them."""
        result = PipelineRunResult()
        started = time.perf_counter()
        for collector in self._collectors:
            if due is not None and collector.name not in due:
                result.sources.append(SourceRunResult(source_name=collector.name, not_due=True))
                continue
            source_result = await self._run_source(collector)
            result.sources.append(source_result)
            result.total_created += source_result.created
        result.duration_ms = _elapsed_ms(started)
        logger.info(
            "ingest_run created=%d sources=%d not_due=%d errors=%d duration_ms=%d",
            result.total_created,
            len(result.sources),
            sum(1 for s in result.sources if s.not_due),
            sum(len(s.errors) for s in result.sources),
            result.duration_ms,
        )
        return result

    async def _run_source(self, collector: Collector) -> SourceRunResult:
        source_result = SourceRunResult(source_name=collector.name)
        started = time.perf_counter()
        try:
            items = await collector.collect()
        except Exception as exc:  # noqa: BLE001 — isolate source failures
            logger.warning("Collector %s failed: %s", collector.name, exc)
            source_result.errors.append(f"{type(exc).__name__}: {exc}")
            source_result.duration_ms = _elapsed_ms(started)
            return source_result

        source_result.collected = len(items)
        for item in items:
            if not item.title.strip() or not item.url.strip() or not is_http_url(item.url):
                source_result.skipped += 1
                continue
            try:
                _, created = await store_item(self._raw_items, item)
                if created:
                    source_result.created += 1
                else:
                    source_result.duplicates += 1
            except Exception as exc:  # noqa: BLE001
                logger.exception("Failed storing item from %s", collector.name)
                source_result.failed += 1
                source_result.errors.append(f"{item.title}: {exc}")

        source_result.duration_ms = _elapsed_ms(started)
        logger.info(
            "source_run source=%s collected=%d created=%d duplicates=%d skipped=%d "
            "failed=%d duration_ms=%d",
            collector.name,
            source_result.collected,
            source_result.created,
            source_result.duplicates,
            source_result.skipped,
            source_result.failed,
            source_result.duration_ms,
        )
        return source_result


def _elapsed_ms(started: float) -> int:
    return int((time.perf_counter() - started) * 1000)


async def store_item(
    raw_items: RawItemRepository, item: CollectedItem, origin: str = "collected"
) -> tuple[RawItemRecord, bool]:
    """Dedupe (content hash, then canonical URL) and store one collected item.

    Returns (record, created). A duplicate gets its popularity metrics refreshed and the
    stored record is returned. Used by scheduled collection and by live web search.

    ``origin`` is "collected" for scheduled collection and "web" for a reader's web search;
    web items stay out of the feed. If scheduled collection later finds an item that a web
    search stored first, the item joins the feed (origin becomes "collected").
    """
    if not is_http_url(item.url):
        raise ValueError(f"refusing non-http(s) URL: {item.url}")
    digest = item.content_hash or content_hash(item.url, item.title, item.extracted_content)
    existing = await raw_items.find_by_content_hash(digest)
    if existing is None:
        existing = await raw_items.find_by_url(item.url)
    if existing is not None:
        if item.metrics:
            await raw_items.update_metrics(existing.id, dict(item.metrics))
        if existing.origin == "web" and origin == "collected":
            await raw_items.set_origin(existing.id, "collected")
            existing.origin = "collected"
        return existing, False
    try:
        record = await raw_items.save(
            RawItemRecord(
                id=str(uuid4()),
                source_name=item.source_name,
                source_type=item.source_type,
                title=item.title.strip(),
                url=item.url,
                canonical_url=canonicalize_url(item.url),
                extracted_content=item.extracted_content,
                content_hash=digest,
                processing_status=ProcessingStatus.COLLECTED,
                collected_at=utc_now(),
                published_at=item.published_at,
                external_id=item.external_id,
                metrics=dict(item.metrics),
                tags=list(item.tags),
                extra=with_keywords(
                    dict(item.extra), item.title, item.extracted_content, item.url, list(item.tags)
                ),
                origin=origin,
            )
        )
    except DuplicateItemError:
        existing = await raw_items.find_by_content_hash(digest)
        if existing is None:
            existing = await raw_items.find_by_url(item.url)
        if existing is None:
            raise
        if item.metrics:
            await raw_items.update_metrics(existing.id, dict(item.metrics))
        if existing.origin == "web" and origin == "collected":
            await raw_items.set_origin(existing.id, "collected")
            existing.origin = "collected"
        return existing, False
    return record, True
