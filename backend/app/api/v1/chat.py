"""Per-user chat threads. The client sends only the new question."""

from fastapi import APIRouter, HTTPException, Query, Request

from app.adapters.ratelimit import SlidingWindowRateLimiter
from app.api.deps import CurrentUser, check_origin, get_container, rate_limit_keys
from app.api.v1.schemas import (
    ChatMessageIn,
    ChatResponse,
    ChatSourceOut,
    ChatThreadCreate,
    ChatThreadDetailOut,
    ChatThreadListOut,
    ChatThreadOut,
    ChatThreadPatch,
    ChatTurnOut,
    ChatTurnRequest,
)
from app.application.chat import ChatGenerationError, ChatOutcome
from app.application.chat_threads import (
    ChatThreadBusyError,
    ChatThreadModeError,
    ChatThreadNotFoundError,
)
from app.application.dto import ItemNotFoundError
from app.domain.chat import ChatThread, ChatTurnRecord
from app.domain.errors import LlmBudgetExceededError
from app.domain.user import PublicUser

router = APIRouter()


def _enforce_limit(
    limiter: SlidingWindowRateLimiter | None,
    request: Request,
    user: PublicUser,
) -> None:
    if limiter is None:
        return
    retry_after = 0
    for key in rate_limit_keys(request, user):
        decision = limiter.hit(key)
        if not decision.allowed:
            retry_after = max(retry_after, decision.retry_after_seconds)
    if retry_after:
        raise HTTPException(
            status_code=429,
            detail=f"Too many chat requests. Try again in {retry_after}s.",
            headers={"Retry-After": str(retry_after)},
        )


def _budget_exhausted(exc: LlmBudgetExceededError) -> HTTPException:
    from app.domain.entities import utc_now

    seconds = max(60, int((exc.resets_at - utc_now()).total_seconds()))
    return HTTPException(
        status_code=503,
        detail="Today's free AI budget is used up. It resets at 05:30 IST (00:00 UTC).",
        headers={"Retry-After": str(seconds)},
    )


def thread_out(thread: ChatThread) -> ChatThreadOut:
    return ChatThreadOut(
        id=thread.id,
        mode=thread.mode.value,
        item_id=thread.item_id or None,
        item_title=thread.item_title,
        title=thread.title,
        pinned=thread.pinned,
        created_at=thread.created_at,
        updated_at=thread.updated_at,
        message_count=thread.message_count,
        last_seq=thread.last_seq,
    )


def turn_out(turn: ChatTurnRecord) -> ChatTurnOut:
    return ChatTurnOut(
        seq=turn.seq,
        question=turn.question,
        answer=turn.answer,
        sources=[ChatSourceOut(**s.__dict__) for s in turn.sources],
        follow_ups=list(turn.follow_ups),
        scope=turn.scope,
        model=turn.model,
        created_at=turn.created_at,
    )


def chat_out(outcome: ChatOutcome, thread: ChatThread) -> ChatResponse:
    item_id = thread.item_id or None
    return ChatResponse(
        thread_id=thread.id,
        item_id=item_id,
        reply=ChatMessageIn(role="assistant", content=outcome.reply.content),
        model=outcome.reply.model,
        context_chunks=outcome.context_chunks,
        follow_ups=outcome.follow_ups,
        scope=outcome.scope,
        mode=thread.mode.value if thread.mode.value in {"post", "library"} else "library",
        sources=[ChatSourceOut(**s.__dict__) for s in outcome.sources],
    )


async def generate_turn(
    request: Request,
    user: PublicUser,
    thread_id: str,
    content: str,
    client_id: str | None = None,
) -> ChatResponse:
    check_origin(request)
    container = get_container(request)
    if not content.strip():
        raise HTTPException(status_code=422, detail="The question is empty")
    try:
        if await container.chat_thread_store.get(thread_id, user.id) is None:
            raise ChatThreadNotFoundError(thread_id)
    except ChatThreadNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Thread not found") from exc
    _enforce_limit(container.chat_limiter, request, user)
    try:
        result = await container.chat_threads().append_and_generate(
            user.id, thread_id, content, client_id=client_id
        )
    except ChatThreadNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Thread not found") from exc
    except ChatThreadBusyError as exc:
        raise HTTPException(
            status_code=409, detail="This chat is already answering. Try again in a moment."
        ) from exc
    except ItemNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Item not found") from exc
    except ChatThreadModeError as exc:
        raise HTTPException(
            status_code=422, detail="This thread mode is not available yet"
        ) from exc
    except LlmBudgetExceededError as exc:
        raise _budget_exhausted(exc) from exc
    except ChatGenerationError as exc:
        raise HTTPException(
            status_code=502, detail="The assistant is unavailable right now. Try again shortly."
        ) from exc
    return chat_out(result.outcome, result.thread)


@router.get("/api/v1/chat/threads", response_model=ChatThreadListOut)
async def list_threads(
    request: Request,
    user: CurrentUser,
    mode: str | None = Query(default=None),
    item_id: str | None = Query(default=None, max_length=64),
    q: str | None = Query(default=None, max_length=200),
    cursor: str | None = Query(default=None, max_length=200),
    limit: int = Query(default=30, ge=1, le=100),
    hide_empty: bool = Query(default=True),
) -> ChatThreadListOut:
    container = get_container(request)
    threads, next_cursor = await container.chat_threads().list_threads(
        user.id,
        mode=mode,
        item_id=item_id,
        query=q,
        limit=limit,
        cursor=cursor,
        hide_empty=hide_empty if not item_id else False,
    )
    return ChatThreadListOut(
        threads=[thread_out(t) for t in threads],
        next_cursor=next_cursor,
    )


@router.post("/api/v1/chat/threads", response_model=ChatThreadOut)
async def create_thread(
    body: ChatThreadCreate, request: Request, user: CurrentUser
) -> ChatThreadOut:
    check_origin(request)
    try:
        thread = await get_container(request).chat_threads().create_thread(
            user.id, body.mode, body.item_id
        )
    except ItemNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Item not found") from exc
    except ChatThreadModeError as exc:
        raise HTTPException(status_code=422, detail="Unsupported chat mode") from exc
    return thread_out(thread)


@router.delete("/api/v1/chat/threads")
async def delete_all_threads(request: Request, user: CurrentUser) -> dict[str, bool]:
    check_origin(request)
    await get_container(request).chat_threads().delete_all(user.id)
    return {"ok": True}


@router.get("/api/v1/chat/threads/{thread_id}", response_model=ChatThreadDetailOut)
async def get_thread(
    thread_id: str,
    request: Request,
    user: CurrentUser,
    before: int | None = Query(default=None, ge=1),
    limit: int = Query(default=30, ge=1, le=100),
) -> ChatThreadDetailOut:
    try:
        detail = await get_container(request).chat_threads().get_thread(
            user.id, thread_id, before_seq=before, limit=limit
        )
    except ChatThreadNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Thread not found") from exc
    return ChatThreadDetailOut(
        **thread_out(detail.thread).model_dump(),
        turns=[turn_out(t) for t in detail.turns],
        has_more=detail.has_more,
        next_before=detail.next_before,
    )


@router.patch("/api/v1/chat/threads/{thread_id}", response_model=ChatThreadOut)
async def patch_thread(
    thread_id: str, body: ChatThreadPatch, request: Request, user: CurrentUser
) -> ChatThreadOut:
    check_origin(request)
    try:
        thread = await get_container(request).chat_threads().patch_thread(
            user.id, thread_id, title=body.title, pinned=body.pinned
        )
    except ChatThreadNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Thread not found") from exc
    return thread_out(thread)


@router.post("/api/v1/chat/threads/{thread_id}/messages", response_model=ChatResponse)
async def send_message(
    thread_id: str, body: ChatTurnRequest, request: Request, user: CurrentUser
) -> ChatResponse:
    return await generate_turn(request, user, thread_id, body.content, body.client_id)


@router.delete("/api/v1/chat/threads/{thread_id}")
async def delete_thread(thread_id: str, request: Request, user: CurrentUser) -> dict[str, bool]:
    check_origin(request)
    try:
        await get_container(request).chat_threads().delete_thread(user.id, thread_id)
    except ChatThreadNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Thread not found") from exc
    return {"ok": True}
