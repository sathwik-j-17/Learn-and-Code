"""The signed-in reader's private item state. ``GET /api/v1/me`` stays on the auth router."""

from fastapi import APIRouter, HTTPException, Query, Request

from app.api.deps import CurrentUser, check_origin, get_container
from app.api.v1.routes import feed_item_out
from app.api.v1.schemas import (
    BookmarkCreate,
    BookmarkListOut,
    BookmarkOut,
    FeedbackIn,
    FeedbackOut,
)
from app.application.bookmarks import SAVED_LIMIT
from app.application.dto import ItemNotFoundError

router = APIRouter()


@router.get("/api/v1/me/bookmarks", response_model=BookmarkListOut)
async def list_bookmarks(
    request: Request,
    user: CurrentUser,
    limit: int = Query(default=SAVED_LIMIT, ge=1, le=SAVED_LIMIT),
) -> BookmarkListOut:
    container = get_container(request)
    items = await container.bookmarks().list_saved(user.id, limit)
    items = await container.item_state().enrich(user.id, items)
    for item in items:
        item.bookmarked = True
    return BookmarkListOut(items=[feed_item_out(i) for i in items], count=len(items))


@router.post("/api/v1/me/bookmarks", response_model=BookmarkOut)
async def save_bookmark(body: BookmarkCreate, request: Request, user: CurrentUser) -> BookmarkOut:
    check_origin(request)
    container = get_container(request)
    try:
        bookmark, item = await container.bookmarks().save(user.id, body.item_id)
    except ItemNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Item not found") from exc
    await container.item_state().enrich(user.id, [item])
    item.bookmarked = True
    return BookmarkOut(
        id=bookmark.id,
        item_id=bookmark.item_id,
        created_at=bookmark.created_at,
        item=feed_item_out(item),
    )


@router.delete("/api/v1/me/bookmarks/{item_id}")
async def remove_bookmark(item_id: str, request: Request, user: CurrentUser) -> dict[str, bool]:
    check_origin(request)
    await get_container(request).bookmarks().delete(user.id, item_id)
    return {"ok": True}


@router.put("/api/v1/me/items/{item_id}/feedback", response_model=FeedbackOut)
async def set_feedback(
    item_id: str, body: FeedbackIn, request: Request, user: CurrentUser
) -> FeedbackOut:
    check_origin(request)
    try:
        vote = await get_container(request).feedback().set(user.id, item_id, body.value)
    except ItemNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Item not found") from exc
    return FeedbackOut(item_id=vote.item_id, value=vote.value, updated_at=vote.updated_at)


@router.delete("/api/v1/me/items/{item_id}/feedback")
async def clear_feedback(item_id: str, request: Request, user: CurrentUser) -> dict[str, bool]:
    check_origin(request)
    await get_container(request).feedback().clear(user.id, item_id)
    return {"ok": True}
