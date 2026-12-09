from fastapi import APIRouter, HTTPException, Query, Request

from app.api.v1.schemas import (
    ChatRequest,
    DiscoveryOut,
    FeedItemOut,
    FeedResponse,
    HealthResponse,
    ItemDetailOut,
    PipelineRunResponse,
    SourceRunOut,
    SummarizeResponse,
)
from app.application.dto import ItemNotFoundError, SummaryGenerationError
from app.core.container import AppContainer
from app.domain.entities import FeedItem, RankedDiscovery
from app.domain.enums import FeedSection

router = APIRouter()


def _container(request: Request) -> AppContainer:
    return request.app.state.container


def _feed_item_out(item: FeedItem) -> FeedItemOut:
    raw = item.raw
    return FeedItemOut(
        id=raw.id,
        title=raw.title,
        snippet=item.snippet,
        url=raw.url,
        source_name=raw.source_name,
        source_type=raw.source_type.value,
        section=item.section,
        published_at=raw.published_at,
        collected_at=raw.collected_at,
        metrics=raw.metrics,
        tags=raw.tags,
        extra=raw.extra,
        rank_score=item.rank_score,
        summary_status=raw.summary_status.value,
    )


def _discovery_out(item: RankedDiscovery) -> DiscoveryOut:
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
    )


@router.get("/health", response_model=HealthResponse)
async def health(request: Request) -> HealthResponse:
    container = _container(request)
    settings = container.settings
    llm = container.llm
    name = getattr(llm, "name", settings.llm_provider)
    model = getattr(llm, "model", "")
    return HealthResponse(
        status="ok",
        use_mock_llm=name == "mock",
        llm_provider=name,
        llm_model=model,
        llm_chain=getattr(llm, "chain", [f"{name}:{model}"]),
        collector_mode=settings.collector_mode,
        sources=[c.name for c in container.collectors],
    )


@router.get("/api/v1/feed", response_model=FeedResponse)
async def get_feed(
    request: Request,
    limit: int = Query(default=20, ge=1, le=100),
    section: FeedSection | None = FeedSection.NEWS,
    source_type: str | None = Query(default=None),
) -> FeedResponse:
    """Ranked raw items (no LLM). ``section=news`` (default) or ``hub`` (HF Hub radar)."""
    items = await _container(request).list_feed().execute(
        limit=limit,
        section=section.value if section else None,
        source_type=source_type,
    )
    return FeedResponse(
        items=[_feed_item_out(i) for i in items],
        count=len(items),
        section=section.value if section else None,
    )


@router.get("/api/v1/items/{item_id}", response_model=ItemDetailOut)
async def get_item(item_id: str, request: Request) -> ItemDetailOut:
    """Raw item plus cached summary if present. Never generates."""
    found = await _container(request).get_item().execute(item_id)
    if found is None:
        raise HTTPException(status_code=404, detail="Item not found")
    item, summary = found
    return ItemDetailOut(
        item=_feed_item_out(item),
        summary=_discovery_out(summary) if summary else None,
    )


@router.post("/api/v1/items/{item_id}/summarize", response_model=SummarizeResponse)
async def summarize_item(item_id: str, request: Request) -> SummarizeResponse:
    """Generate the plain-language summary once, cache it, return it."""
    try:
        outcome = await _container(request).summarize_item().execute(item_id)
    except ItemNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Item not found") from exc
    except SummaryGenerationError as exc:
        raise HTTPException(
            status_code=502, detail="Summary generation failed. Try again shortly."
        ) from exc
    return SummarizeResponse(
        item_id=outcome.raw.id,
        cached=outcome.cached,
        summary=_discovery_out(outcome.discovery),
    )


@router.post("/api/v1/items/{item_id}/chat")
async def chat_with_item(item_id: str, body: ChatRequest, request: Request):
    raise HTTPException(status_code=501, detail="Chat with this post is not implemented yet")


@router.get("/api/v1/discoveries/{discovery_id}", response_model=DiscoveryOut)
async def get_discovery(discovery_id: str, request: Request) -> DiscoveryOut:
    """Cached explanation by its own id (kept for backwards compatibility)."""
    item = await _container(request).get_discovery().execute(discovery_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Discovery not found")
    return _discovery_out(item)


@router.post("/api/v1/pipeline/run", response_model=PipelineRunResponse)
async def run_pipeline(request: Request) -> PipelineRunResponse:
    """Collect → dedupe → store raw items. No LLM spend."""
    result = await _container(request).run_ingest().execute()
    return PipelineRunResponse(
        ok=result.ok,
        total_created=result.total_created,
        sources=[
            SourceRunOut(
                source_name=s.source_name,
                collected=s.collected,
                created=s.created,
                duplicates=s.duplicates,
                skipped=s.skipped,
                failed=s.failed,
                duration_ms=s.duration_ms,
                errors=s.errors,
            )
            for s in result.sources
        ],
    )
