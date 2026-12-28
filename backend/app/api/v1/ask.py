"""Ask this paper and ask this concept."""

from fastapi import APIRouter, HTTPException, Request

from app.api.deps import CurrentUser, check_origin, get_container
from app.api.v1.routes import (
    _budget_exhausted,
    _discovery_out,
    _enforce_limit,
    _search_items,
    feed_item_out,
)
from app.api.v1.schemas import AskConceptIn, AskConceptOut, AskPaperIn, AskPaperOut, ChatSourceOut
from app.application.ask_concept import InvalidConceptError, clean_concept
from app.application.ask_paper import (
    InvalidPaperQueryError,
    PaperFetchError,
    PaperNotFoundError,
    PaperSummaryError,
)
from app.application.chat import ChatGenerationError
from app.application.dto import SummaryBusyError
from app.application.list_feed import to_feed_item
from app.application.related import parse_arxiv_query
from app.domain.errors import LlmBudgetExceededError

router = APIRouter()

_BAD_QUERY = "Paste an arXiv id like 1706.03762 or an arxiv.org link."


def _summary_failed(exc: PaperSummaryError) -> HTTPException:
    cause = exc.cause
    if isinstance(cause, LlmBudgetExceededError):
        error = _budget_exhausted(cause)
    elif isinstance(cause, SummaryBusyError):
        error = HTTPException(
            status_code=503,
            detail="The AI summarizer is busy right now. Retrying shortly.",
            headers={"Retry-After": str(cause.retry_after)},
        )
    else:
        error = HTTPException(
            status_code=502, detail="Summary generation failed. Try again shortly."
        )
    error.detail = {"message": error.detail, "item_id": exc.item_id}
    return error


@router.post("/api/v1/ask/paper", response_model=AskPaperOut)
async def ask_paper(body: AskPaperIn, request: Request, user: CurrentUser) -> AskPaperOut:
    """Resolve an arXiv id or URL to a stored paper, its summary and the reader's thread."""
    check_origin(request)
    container = get_container(request)
    if parse_arxiv_query(body.query) is None:
        raise HTTPException(status_code=422, detail=_BAD_QUERY)
    _enforce_limit(container.summary_limiter, request, "paper", user)
    try:
        result = await container.ask_paper().execute(user.id, body.query)
    except InvalidPaperQueryError as exc:
        raise HTTPException(status_code=422, detail=_BAD_QUERY) from exc
    except PaperNotFoundError as exc:
        raise HTTPException(status_code=404, detail="arXiv has no paper with that id.") from exc
    except PaperFetchError as exc:
        raise HTTPException(
            status_code=502, detail="Could not reach arXiv right now. Try again shortly."
        ) from exc
    except PaperSummaryError as exc:
        raise _summary_failed(exc) from exc
    raw = await container.raw_items.get(result.summary.raw.id) or result.summary.raw
    card = to_feed_item(raw, container.ranker.score(raw))
    await container.item_state().enrich(user.id, [card])
    return AskPaperOut(
        item=feed_item_out(card),
        summary=_discovery_out(result.summary.discovery),
        thread_id=result.thread.id,
        created=result.created,
        cached=result.summary.cached,
    )


_BAD_CONCEPT = "Type a concept between 2 and 80 characters."


@router.post("/api/v1/ask/concept", response_model=AskConceptOut)
async def ask_concept(body: AskConceptIn, request: Request, user: CurrentUser) -> AskConceptOut:
    """Define a concept with related radar items and start a concept thread for it."""
    check_origin(request)
    container = get_container(request)
    try:
        clean_concept(body.concept)
    except InvalidConceptError as exc:
        raise HTTPException(status_code=422, detail=_BAD_CONCEPT) from exc
    _enforce_limit(container.chat_limiter, request, "chat", user)
    try:
        result = await container.ask_concept().execute(user.id, body.concept)
    except InvalidConceptError as exc:
        raise HTTPException(status_code=422, detail=_BAD_CONCEPT) from exc
    except LlmBudgetExceededError as exc:
        raise _budget_exhausted(exc) from exc
    except ChatGenerationError as exc:
        raise HTTPException(
            status_code=502, detail="The assistant is unavailable right now. Try again shortly."
        ) from exc
    outcome = result.outcome
    return AskConceptOut(
        concept=result.concept,
        definition=outcome.reply.content,
        sources=[ChatSourceOut(**s.__dict__) for s in outcome.sources],
        related=await _search_items(container, result.related, user.id),
        thread_id=result.thread.id,
        scope=outcome.scope,
    )
