
from fastapi import APIRouter, HTTPException, Query, Request

from app.api.v1.schemas import (
    DiscoveryOut,
    FeedResponse,
    HealthResponse,
    PipelineRunResponse,
    SourceRunOut,
)
from app.core.container import AppContainer
from app.domain.entities import RankedDiscovery

router = APIRouter()


def _container(request: Request) -> AppContainer:
    return request.app.state.container


def _to_out(item: RankedDiscovery) -> DiscoveryOut:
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
        rank_score=item.rank_score,
        source_name=item.source_name,
        source_type=item.source_type,
        source_url=item.source_url,
        source_links=item.source_links,
        model=item.model,
        prompt_version=item.prompt_version,
        generated_at=item.generated_at,
        published_at=item.published_at,
    )


@router.get("/health", response_model=HealthResponse)
async def health(request: Request) -> HealthResponse:
    container = _container(request)
    settings = container.settings
    return HealthResponse(
        status="ok",
        use_mock_llm=settings.use_mock_llm,
        llm_provider=settings.llm_provider,
        llm_model=settings.llm_model,
    )

@router.get("/api/v1/feed", response_model=FeedResponse)
async def get_feed(
    request: Request,
    limit: int = Query(default=20, ge=1, le=100),
    category: str | None = Query(default=None),
) -> FeedResponse:
    items = await _container(request).list_feed().execute(limit=limit, category=category)
    return FeedResponse(items=[_to_out(i) for i in items], count=len(items))


@router.get("/api/v1/discoveries/{discovery_id}", response_model=DiscoveryOut)
async def get_discovery(discovery_id: str, request: Request) -> DiscoveryOut:
    item = await _container(request).get_discovery().execute(discovery_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Discovery not found")
    return _to_out(item)


@router.post("/api/v1/pipeline/run", response_model=PipelineRunResponse)
async def run_pipeline(request: Request) -> PipelineRunResponse:
    result = await _container(request).run_ingest().execute()
    return PipelineRunResponse(
        ok=result.ok,
        total_explained=result.total_explained,
        sources=[
            SourceRunOut(
                source_name=s.source_name,
                collected=s.collected,
                created=s.created,
                duplicates=s.duplicates,
                explained=s.explained,
                failed=s.failed,
                errors=s.errors,
            )
            for s in result.sources
        ],
    )
