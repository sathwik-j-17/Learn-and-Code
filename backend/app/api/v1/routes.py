import hmac
import os

from fastapi import APIRouter, Header, HTTPException, Query, Request

from app.adapters.ratelimit import SlidingWindowRateLimiter
from app.api.v1.schemas import (
    ChatMessageIn,
    ChatRequest,
    ChatResponse,
    ChatSourceOut,
    DeepDiveResponse,
    DiscoveryOut,
    FeedItemOut,
    FeedResponse,
    HealthResponse,
    IngestRunOut,
    ItemDetailOut,
    LastIngestOut,
    PipelineRunResponse,
    QuotaOut,
    QuotaResponse,
    ReadyResponse,
    RelatedPaperOut,
    RelatedPapersResponse,
    RunsResponse,
    SearchInterpretationOut,
    SearchResponse,
    SearchSourceOut,
    SourceRunOut,
    StudyChatRequest,
    SummarizeResponse,
    UsageResponse,
)
from app.application.chat import ChatGenerationError, ChatOutcome
from app.application.dto import (
    ItemNotFoundError,
    SummaryBusyError,
    SummaryGenerationError,
    SummaryNotReadyError,
)
from app.application.list_feed import to_feed_item
from app.application.search import SearchFilters
from app.core.container import AppContainer, IngestAlreadyRunningError
from app.core.database import ping_db
from app.core.scheduler import next_run_time
from app.domain.entities import ChatMessage, FeedItem, IngestRunRecord, RankedDiscovery, utc_now
from app.domain.enums import FeedSection, ItemKind
from app.domain.errors import LlmBudgetExceededError

router = APIRouter()


def _container(request: Request) -> AppContainer:
    return request.app.state.container


def _client_key(request: Request) -> str:
    settings = _container(request).settings
    if settings.trust_proxy_headers:
        forwarded = request.headers.get("x-forwarded-for", "")
        if forwarded:
            return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def _require_pipeline_token(request: Request, token: str | None) -> None:
    """Shared-secret check (header ``X-Pipeline-Token``) when PIPELINE_TOKEN is set."""
    expected = _container(request).settings.pipeline_token
    if not expected:
        if os.environ.get("RENDER") or os.environ.get("RENDER_SERVICE_ID"):
            raise HTTPException(
                status_code=503, detail="PIPELINE_TOKEN is not configured on this server"
            )
        return
    if not token or not hmac.compare_digest(token.encode(), expected.encode()):
        raise HTTPException(status_code=401, detail="Missing or invalid X-Pipeline-Token")


def _enforce_limit(limiter: SlidingWindowRateLimiter | None, request: Request, what: str) -> None:
    if limiter is None:
        return
    decision = limiter.hit(_client_key(request))
    if not decision.allowed:
        raise HTTPException(
            status_code=429,
            detail=f"Too many {what} requests. Try again in {decision.retry_after_seconds}s.",
            headers={"Retry-After": str(decision.retry_after_seconds)},
        )


def _budget_exhausted(exc: LlmBudgetExceededError) -> HTTPException:
    seconds = max(60, int((exc.resets_at - utc_now()).total_seconds()))
    return HTTPException(
        status_code=503,
        detail="Today's free AI budget is used up. It resets at 05:30 IST (00:00 UTC).",
        headers={"Retry-After": str(seconds)},
    )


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
        kind=item.kind,
        key_points=item.key_points,
        use_it_if=item.use_it_if,
        facts=item.facts,
        level=item.level,
        tags=item.tags,
    )


async def _mongo_status(request: Request) -> str:
    client = getattr(request.app.state, "mongo_client", None)
    if client is None:
        return "unknown"
    return "ok" if await ping_db(client) else "error"


@router.get("/health", response_model=HealthResponse)
async def health(request: Request) -> HealthResponse:
    """Liveness: the process is up. Always HTTP 200 so Render's health check stays
    green during a brief Mongo blip. ``mongo`` reports connectivity; use ``/ready``
    when a 503 on a dead database is required."""
    container = _container(request)
    settings = container.settings
    llm = container.llm
    last_ingest = await _last_ingest(container)
    name = getattr(llm, "name", settings.llm_provider)
    model = getattr(llm, "model", "")
    mongo = await _mongo_status(request)
    return HealthResponse(
        status="ok" if mongo != "error" else "degraded",
        use_mock_llm=name == "mock",
        llm_provider=name,
        llm_model=model,
        llm_chain=getattr(llm, "chain", [f"{name}:{model}"]),
        collector_mode=settings.collector_mode,
        sources=[c.name for c in container.collectors],
        scheduler_enabled=settings.scheduler_enabled,
        next_ingest_at=next_run_time(getattr(request.app.state, "scheduler", None)),
        pipeline_protected=bool(settings.pipeline_token),
        last_ingest=last_ingest,
        mongo=mongo,
    )


@router.get("/ready", response_model=ReadyResponse)
async def ready(request: Request) -> ReadyResponse:
    """Readiness: 503 when MongoDB does not answer a ping."""
    mongo = await _mongo_status(request)
    if mongo == "error":
        raise HTTPException(status_code=503, detail="MongoDB is unavailable")
    return ReadyResponse(status="ok", mongo=mongo)


async def _last_ingest(container: AppContainer) -> LastIngestOut | None:
    """Newest run from the stored history; health must never fail because of it."""
    try:
        runs = await container.ingest_runs.list_recent(1)
    except Exception:  # noqa: BLE001
        return None
    if not runs:
        return None
    run = runs[0]
    return LastIngestOut(
        started_at=run.started_at,
        finished_at=run.finished_at,
        trigger=run.trigger,
        ok=run.ok,
        total_created=run.total_created,
        minutes_ago=max(0, int((utc_now() - run.finished_at).total_seconds() // 60)),
    )


def _run_out(run: IngestRunRecord) -> IngestRunOut:
    return IngestRunOut(**run.__dict__)


@router.get("/api/v1/feed", response_model=FeedResponse)
async def get_feed(
    request: Request,
    limit: int = Query(default=20, ge=1, le=100),
    section: FeedSection | None = FeedSection.NEWS,
    source_type: str | None = Query(default=None),
    kind: str | None = Query(
        default=None,
        description="Comma-separated: paper, model, repo, news, discussion. "
        "When given it replaces the section filter.",
    ),
) -> FeedResponse:
    """Ranked raw items (no LLM). ``section=news`` (default) or ``hub`` (HF Hub radar).
    ``kind`` filters by type across both sections (the web app's type chips)."""
    kinds = _parse_kinds(kind)
    if kinds:
        section = None
    items = await _container(request).list_feed().execute(
        limit=limit,
        section=section.value if section else None,
        source_type=source_type,
        kinds=kinds,
    )
    return FeedResponse(
        items=[_feed_item_out(i) for i in items],
        count=len(items),
        section=section.value if section else None,
    )


def _parse_kinds(value: str | None) -> set[str]:
    if not value:
        return set()
    wanted = {part.strip().lower() for part in value.split(",") if part.strip()}
    unknown = wanted - {k.value for k in ItemKind}
    if unknown:
        raise HTTPException(status_code=422, detail=f"Unknown kind: {', '.join(sorted(unknown))}")
    return wanted


def _search_items(container: AppContainer, records: list) -> list[FeedItemOut]:
    return [_feed_item_out(to_feed_item(r, container.ranker.score(r))) for r in records]


@router.get("/api/v1/search", response_model=SearchResponse)
async def search(
    request: Request,
    q: str = Query(min_length=2, max_length=200),
    limit: int = Query(default=20, ge=1, le=50),
    kind: str | None = Query(
        default=None, description="Comma-separated: paper, model, repo, news, discussion."
    ),
    source_type: str | None = Query(default=None, description="Comma-separated source types."),
    since_days: int | None = Query(
        default=None, ge=1, le=3650, description="Only posts from the last N days."
    ),
) -> SearchResponse:
    """Search stored items. Understands plain questions (filler words are ignored, quoted
    phrases and "latest" / "best" are honoured), matches parts of names, and orders by
    relevance, freshness and popularity. Never calls an external API or an LLM."""
    container = _container(request)
    _enforce_limit(container.search_limiter, request, "search")
    kinds = _parse_kinds(kind)
    filters = SearchFilters(
        kinds=frozenset(kinds),
        source_types=frozenset(s.strip() for s in (source_type or "").split(",") if s.strip()),
        since_days=since_days,
    )
    result = await container.local_search().execute(q, limit, filters)
    items = []
    for hit in result.hits:
        out = _feed_item_out(to_feed_item(hit.record, container.ranker.score(hit.record)))
        out.matched = hit.matched
        out.matched_in = hit.matched_in
        out.match_via = hit.via
        items.append(out)
    parsed = result.query
    return SearchResponse(
        query=q.strip(),
        items=items,
        count=len(items),
        interpreted=SearchInterpretationOut(
            terms=list(parsed.terms),
            phrases=list(parsed.phrases),
            ignored=list(parsed.ignored),
            recent=parsed.recent,
            popular=parsed.popular,
            is_question=parsed.is_question,
            kinds=sorted(kinds),
            since_days=since_days,
        ),
    )


@router.post("/api/v1/search/web", response_model=SearchResponse)
async def search_web(
    request: Request, q: str = Query(min_length=2, max_length=200)
) -> SearchResponse:
    """"Search the web": fetch fresh results from HF Hub, arXiv, Hacker News and GitHub,
    store them (deduped like collection) and return them. Only runs when the reader asks;
    rate-limited per IP and cached per query for WEB_SEARCH_CACHE_MINUTES."""
    container = _container(request)
    if container.live_search is None:
        raise HTTPException(status_code=503, detail="Web search is not configured here.")
    if not container.live_search.is_cached(q):  # cache hits cost nothing upstream
        _enforce_limit(container.web_search_limiter, request, "web search")
    result = await container.live_search.execute(q)
    items = _search_items(container, result.items)
    return SearchResponse(
        query=result.query,
        items=items,
        count=len(items),
        mode="web",
        cached=result.cached,
        sources=[SearchSourceOut(**o.__dict__) for o in result.sources],
    )


@router.get("/api/v1/search/web/quota", response_model=QuotaResponse)
async def web_search_quota(request: Request) -> QuotaResponse:
    """How much of each metered free-tier web source (Tavily) has been used this period.
    Empty when none is configured, so the page shows nothing."""
    container = _container(request)
    quotas = [
        QuotaOut(name=a.name, used=await a.used(), cap=a.cap, period=a.period)
        for a in container.allowances.values()
    ]
    return QuotaResponse(quotas=quotas)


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


@router.get("/api/v1/items/{item_id}/related", response_model=RelatedPapersResponse)
async def related_papers(item_id: str, request: Request) -> RelatedPapersResponse:
    """Papers related to an arXiv paper item (Semantic Scholar). Status "off" when no key is
    configured, so the page simply shows no box. Never breaks the paper card."""
    container = _container(request)
    if container.related_papers is None or not container.related_papers.enabled:
        return RelatedPapersResponse(status="off")
    _enforce_limit(container.search_limiter, request, "related papers")
    record = await container.raw_items.get(item_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Item not found")
    result = await container.related_papers.execute(record)
    return RelatedPapersResponse(
        status=result.status,
        papers=[
            RelatedPaperOut(
                title=p.title, url=p.url, year=p.year, citations=p.citations, tldr=p.tldr
            )
            for p in result.papers
        ],
    )


@router.post("/api/v1/items/{item_id}/summarize", response_model=SummarizeResponse)
async def summarize_item(item_id: str, request: Request) -> SummarizeResponse:
    """Generate the plain-language summary once, cache it, return it."""
    container = _container(request)
    found = await container.get_item().execute(item_id)
    if found is None:
        raise HTTPException(status_code=404, detail="Item not found")
    if found[1] is None:  # only cache misses can spend tokens, so only they count
        _enforce_limit(container.summary_limiter, request, "summary")
    try:
        outcome = await container.summarize_item().execute(item_id)
    except ItemNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Item not found") from exc
    except LlmBudgetExceededError as exc:
        raise _budget_exhausted(exc) from exc
    except SummaryBusyError as exc:
        raise HTTPException(
            status_code=503,
            detail="The AI summarizer is busy right now. Retrying shortly.",
            headers={"Retry-After": str(exc.retry_after)},
        ) from exc
    except SummaryGenerationError as exc:
        raise HTTPException(
            status_code=502, detail="Summary generation failed. Try again shortly."
        ) from exc
    return SummarizeResponse(
        item_id=outcome.raw.id,
        cached=outcome.cached,
        summary=_discovery_out(outcome.discovery),
    )


@router.post("/api/v1/items/{item_id}/deep-dive", response_model=DeepDiveResponse)
async def deep_dive_item(item_id: str, request: Request) -> DeepDiveResponse:
    """Tier 2 of the card: the longer explanation, generated only when asked and cached on
    the summary. The item must be summarised first (409 otherwise)."""
    container = _container(request)
    use_case = container.deep_dive_item()
    try:
        done = await use_case.cached(item_id)
        if done is not None:
            return DeepDiveResponse(item_id=item_id, cached=True, deep_dive=done.deep_dive)
        _enforce_limit(container.summary_limiter, request, "deep dive")
        text, cached = await use_case.execute(item_id)
    except ItemNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Item not found") from exc
    except SummaryNotReadyError as exc:
        raise HTTPException(
            status_code=409, detail="Open the summary first, then ask to go deeper."
        ) from exc
    except LlmBudgetExceededError as exc:
        raise _budget_exhausted(exc) from exc
    except SummaryBusyError as exc:
        raise HTTPException(
            status_code=503,
            detail="The AI summarizer is busy right now. Retrying shortly.",
            headers={"Retry-After": str(exc.retry_after)},
        ) from exc
    except SummaryGenerationError as exc:
        raise HTTPException(
            status_code=502, detail="The deep dive failed. Try again shortly."
        ) from exc
    return DeepDiveResponse(item_id=item_id, cached=cached, deep_dive=text)


@router.post("/api/v1/items/{item_id}/chat", response_model=ChatResponse)
async def chat_with_item(item_id: str, body: ChatRequest, request: Request) -> ChatResponse:
    """Ask the post (kept as an alias of POST /api/v1/chat with item_id). Rate-limited."""
    return await _chat(request, body.messages, item_id)


@router.post("/api/v1/chat", response_model=ChatResponse)
async def chat(body: StudyChatRequest, request: Request) -> ChatResponse:
    """Unified study chat. With item_id: the post chat. Without: the library chat,
    which answers AI / ML / data / programming questions citing the radar's items.
    Both run the same safety layers and share the per-IP chat limits."""
    return await _chat(request, body.messages, body.item_id)


async def _chat(
    request: Request, body_messages: list[ChatMessageIn], item_id: str | None
) -> ChatResponse:
    container = _container(request)
    if body_messages[-1].role != "user":
        raise HTTPException(status_code=422, detail="The last message must be from the user")
    if item_id is not None and await container.raw_items.get(item_id) is None:
        raise HTTPException(status_code=404, detail="Item not found")
    _enforce_limit(container.chat_limiter, request, "chat")
    messages = [ChatMessage(role=m.role, content=m.content) for m in body_messages]
    try:
        if item_id is None:
            outcome = await container.study_chat().execute(messages)
        else:
            outcome = await container.chat_with_item().execute(item_id, messages)
    except ItemNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Item not found") from exc
    except LlmBudgetExceededError as exc:
        raise _budget_exhausted(exc) from exc
    except ChatGenerationError as exc:
        raise HTTPException(
            status_code=502, detail="The assistant is unavailable right now. Try again shortly."
        ) from exc
    return _chat_out(outcome, item_id)


def _chat_out(outcome: ChatOutcome, item_id: str | None) -> ChatResponse:
    return ChatResponse(
        item_id=item_id,
        reply=ChatMessageIn(role="assistant", content=outcome.reply.content),
        model=outcome.reply.model,
        context_chunks=outcome.context_chunks,
        follow_ups=outcome.follow_ups,
        scope=outcome.scope,
        mode="library" if item_id is None else "post",
        sources=[ChatSourceOut(**s.__dict__) for s in outcome.sources],
    )


@router.get("/api/v1/discoveries/{discovery_id}", response_model=DiscoveryOut)
async def get_discovery(discovery_id: str, request: Request) -> DiscoveryOut:
    """Cached explanation by its own id (kept for backwards compatibility)."""
    item = await _container(request).get_discovery().execute(discovery_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Discovery not found")
    return _discovery_out(item)


@router.post("/api/v1/pipeline/run", response_model=PipelineRunResponse)
async def run_pipeline(
    request: Request,
    x_pipeline_token: str | None = Header(default=None),
    force: bool = Query(default=False, description="Collect every source, ignoring intervals"),
) -> PipelineRunResponse:
    """Collect → dedupe → store raw items. No LLM spend. Protected by PIPELINE_TOKEN.

    Slow sources are skipped (`status: not_due`) until their interval elapses; `force`
    collects everything.
    """
    _require_pipeline_token(request, x_pipeline_token)
    try:
        result = await _container(request).run_ingest_exclusive(trigger="api", force=force)
    except IngestAlreadyRunningError as exc:
        raise HTTPException(status_code=409, detail="An ingest run is already in progress") from exc
    return PipelineRunResponse(
        ok=result.ok,
        total_created=result.total_created,
        run_id=result.run_id,
        duration_ms=result.duration_ms,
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
                status=s.status,
            )
            for s in result.sources
        ],
    )


@router.get("/api/v1/ops/runs", response_model=RunsResponse)
async def ingest_runs(
    request: Request,
    limit: int = Query(default=20, ge=1, le=100),
    x_pipeline_token: str | None = Header(default=None),
) -> RunsResponse:
    """Recent pipeline runs (newest first) with per-source results. Kept 60 days."""
    _require_pipeline_token(request, x_pipeline_token)
    runs = await _container(request).ingest_runs.list_recent(limit)
    return RunsResponse(runs=[_run_out(r) for r in runs])


@router.get("/api/v1/ops/usage", response_model=UsageResponse)
async def llm_usage(
    request: Request,
    x_pipeline_token: str | None = Header(default=None),
) -> UsageResponse:
    """LLM calls, tokens and estimated cost since the process started."""
    _require_pipeline_token(request, x_pipeline_token)
    return UsageResponse(**_container(request).usage.snapshot())
