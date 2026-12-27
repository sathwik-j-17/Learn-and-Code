from datetime import datetime, timezone

from app.adapters.persistence.documents import (
    DiscoveryDocument,
    IngestRunDocument,
    RawItemDocument,
)
from app.domain.entities import DiscoveryDraft, IngestRunRecord, RankedDiscovery, RawItemRecord


def raw_doc_to_entity(doc: RawItemDocument) -> RawItemRecord:
    return RawItemRecord(
        id=str(doc.id),
        source_name=doc.source_name,
        source_type=doc.source_type,
        title=doc.title,
        url=doc.url,
        extracted_content=doc.extracted_content,
        content_hash=doc.content_hash,
        processing_status=doc.processing_status,
        collected_at=doc.collected_at,
        published_at=doc.published_at,
        external_id=doc.external_id,
        canonical_url=doc.canonical_url,
        metrics=dict(doc.metrics),
        tags=list(doc.tags),
        extra=dict(doc.extra),
        full_text=doc.full_text,
        origin=doc.origin,
    )


def discovery_doc_to_entity(doc: DiscoveryDocument) -> RankedDiscovery:
    return RankedDiscovery(
        id=str(doc.id),
        raw_item_id=doc.raw_item_id,
        title=doc.title,
        summary_30s=doc.summary_30s,
        problem=doc.problem,
        how_it_works=doc.how_it_works,
        why_it_matters=doc.why_it_matters,
        who_should_care=doc.who_should_care,
        category=doc.category,
        deep_dive=doc.deep_dive,
        uncertainty_notes=doc.uncertainty_notes,
        relevance_score=doc.relevance_score,
        rank_score=doc.rank_score,
        source_name=doc.source_name,
        source_type=doc.source_type,
        source_url=doc.source_url,
        source_links=list(doc.source_links),
        model=doc.model,
        prompt_version=doc.prompt_version,
        generated_at=doc.generated_at,
        published_at=doc.published_at,
        content_hash=doc.content_hash,
        provider=doc.provider,
        input_tokens=doc.input_tokens,
        output_tokens=doc.output_tokens,
        cost_usd=doc.cost_usd,
        kind=doc.kind,
        key_points=list(doc.key_points),
        use_it_if=doc.use_it_if,
        facts=dict(doc.facts),
        level=doc.level,
        tags=list(doc.tags),
    )


def draft_fields(draft: DiscoveryDraft, source_meta: RawItemRecord) -> dict:
    """Flat field dict shared by the Mongo and in-memory discovery repositories."""
    expl = draft.explanation
    usage = expl.usage
    return {
        "raw_item_id": draft.raw_item_id,
        "title": expl.title,
        "summary_30s": expl.summary_30s,
        "problem": expl.problem,
        "how_it_works": expl.how_it_works,
        "why_it_matters": expl.why_it_matters,
        "who_should_care": expl.who_should_care,
        "category": expl.category.value,
        "deep_dive": expl.deep_dive,
        "uncertainty_notes": expl.uncertainty_notes,
        "relevance_score": expl.relevance_score,
        "rank_score": draft.rank_score,
        "source_name": source_meta.source_name,
        "source_type": source_meta.source_type.value,
        "source_url": source_meta.url,
        "source_links": list(draft.source_links),
        "model": expl.model,
        "prompt_version": expl.prompt_version,
        "generated_at": draft.generated_at,
        "published_at": source_meta.published_at,
        "content_hash": draft.content_hash,
        "provider": usage.provider if usage else "",
        "input_tokens": usage.input_tokens if usage else 0,
        "output_tokens": usage.output_tokens if usage else 0,
        "cost_usd": usage.cost_usd if usage else 0.0,
        "kind": expl.kind,
        "key_points": list(expl.key_points),
        "use_it_if": expl.use_it_if,
        "facts": dict(expl.facts),
        "level": expl.level,
        "tags": list(expl.tags),
    }


def aware_utc(value: datetime) -> datetime:
    """MongoDB hands back naive UTC datetimes; the app compares aware ones."""
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def aware_utc_optional(value: datetime | None) -> datetime | None:
    return None if value is None else aware_utc(value)


def _aware(value: datetime) -> datetime:
    return aware_utc(value)


def run_doc_to_entity(doc: IngestRunDocument) -> IngestRunRecord:
    return IngestRunRecord(
        id=str(doc.id),
        trigger=doc.trigger,
        started_at=_aware(doc.started_at),
        finished_at=_aware(doc.finished_at),
        duration_ms=doc.duration_ms,
        ok=doc.ok,
        total_created=doc.total_created,
        forced=doc.forced,
        sources=list(doc.sources),
    )
