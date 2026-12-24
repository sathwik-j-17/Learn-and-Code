"""Map domain objects to API response models."""

from app.api.v1.schemas import DiscoveryOut, FeedItemOut
from app.domain.entities import FeedItem, RankedDiscovery


def feed_item_out(item: FeedItem) -> FeedItemOut:
    raw = item.raw
    return FeedItemOut(
        id=raw.id,
        title=raw.title,
        snippet=item.snippet,
        url=raw.url,
        source_name=raw.source_name,
        source_type=raw.source_type.value,
        section=item.section,
        kind=item.kind,
        published_at=raw.published_at,
        collected_at=raw.collected_at,
        metrics=raw.metrics,
        tags=raw.tags,
        extra=raw.extra,
        rank_score=item.rank_score,
        summary_status=raw.summary_status.value,
        tldr=item.tldr,
        read_minutes=item.read_minutes,
        card_tags=item.card_tags,
        origin=raw.origin,
    )


def discovery_out(item: RankedDiscovery) -> DiscoveryOut:
    return DiscoveryOut(
        id=item.id,
        raw_item_id=item.raw_item_id,
        title=item.title,
        summary_30s=item.summary_30s,
        problem=item.problem,
        how_it_works=item.how_it_works,
        why_it_matters=item.why_it_matters,
        who_should_care=item.who_should_care,
        category=item.category,
        deep_dive=item.deep_dive,
        uncertainty_notes=item.uncertainty_notes,
        relevance_score=item.relevance_score,
        source_name=item.source_name,
        source_type=item.source_type,
        source_url=item.source_url,
        source_links=item.source_links,
        model=item.model,
        prompt_version=item.prompt_version,
        generated_at=item.generated_at,
        published_at=item.published_at,
        provider=item.provider,
        input_tokens=item.input_tokens,
        output_tokens=item.output_tokens,
        cost_usd=item.cost_usd,
        kind=item.kind,
        key_points=item.key_points,
        use_it_if=item.use_it_if,
        facts=item.facts,
        level=item.level,
        tags=item.tags,
    )
