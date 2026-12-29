"""Slice 3: private bookmarks."""

import asyncio
from datetime import timedelta

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.application.bookmarks import SAVED_LIMIT
from app.application.search import LiveSearchResult
from app.core.container import AppContainer
from app.domain.entities import RawItemRecord, utc_now
from app.domain.enums import ProcessingStatus, SourceType

HEADERS = {"Origin": "http://test"}
EVIL = {"Origin": "https://evil.example"}


async def store(container: AppContainer, item_id: str, **extra) -> RawItemRecord:  # noqa: ANN003
    values = {
        "id": item_id,
        "source_name": "arXiv",
        "source_type": SourceType.ARXIV,
        "title": f"Transformer attention {item_id}",
        "url": f"https://example.com/{item_id}",
        "extracted_content": "A transformer attention method for LLM training.",
        "content_hash": item_id,
        "processing_status": ProcessingStatus.COLLECTED,
        "collected_at": utc_now(),
    }
    values.update(extra)
    return await container.raw_items.save(RawItemRecord(**values))


async def second_user(app: FastAPI) -> AsyncClient:
    other = AsyncClient(transport=ASGITransport(app=app), base_url="http://test")
    registered = await other.post(
        "/api/v1/auth/register",
        json={"email": "other@example.com", "password": "long-enough-password"},
        headers=HEADERS,
    )
    assert registered.status_code == 200, registered.text
    return other


class FakeLive:
    def __init__(self, items: list[RawItemRecord]) -> None:
        self.items = items

    def is_cached(self, query: str, kinds=frozenset()) -> bool:
        return True

    async def execute(self, query: str, filters=None) -> LiveSearchResult:
        return LiveSearchResult(query=query, items=self.items, cached=True)


async def save(client: AsyncClient, item_id: str):  # noqa: ANN201
    return await client.post("/api/v1/me/bookmarks", json={"item_id": item_id}, headers=HEADERS)


async def saved_ids(client: AsyncClient) -> list[str]:
    body = (await client.get("/api/v1/me/bookmarks")).json()
    assert body["count"] == len(body["items"])
    return [i["id"] for i in body["items"]]


async def test_save_is_idempotent_and_delete_removes(auth_client, container):
    await store(container, "a")
    first = await save(auth_client, "a")
    assert first.status_code == 200
    assert first.json()["item"]["bookmarked"] is True
    again = await asyncio.gather(save(auth_client, "a"), save(auth_client, "a"))
    assert {r.json()["id"] for r in again} == {first.json()["id"]}
    assert await saved_ids(auth_client) == ["a"]

    for _ in range(2):
        removed = await auth_client.delete("/api/v1/me/bookmarks/a", headers=HEADERS)
        assert removed.status_code == 200
        assert removed.json() == {"ok": True}
    assert await saved_ids(auth_client) == []


async def test_newest_bookmark_comes_first_and_missing_items_are_skipped(auth_client, container):
    user_id = (await auth_client.get("/api/v1/me")).json()["id"]
    now = utc_now()
    for offset, item_id in enumerate(["old", "gone", "new"]):
        if item_id != "gone":
            await store(container, item_id)
        await container.bookmark_store.add(user_id, item_id, now + timedelta(seconds=offset))
    assert await saved_ids(auth_client) == ["new", "old"]


async def test_saved_list_is_capped(container):
    for n in range(SAVED_LIMIT + 2):
        await store(container, f"i{n}")
        await container.bookmarks().save("u", f"i{n}")
    assert len(await container.bookmarks().list_saved("u")) == SAVED_LIMIT


async def test_bookmarks_are_private(app, auth_client, container):
    await store(container, "a")
    await save(auth_client, "a")
    other = await second_user(app)
    try:
        assert await saved_ids(other) == []
        feed = (await other.get("/api/v1/feed")).json()["items"]
        assert [i["bookmarked"] for i in feed] == [False]
        await other.delete("/api/v1/me/bookmarks/a", headers=HEADERS)
        assert await saved_ids(auth_client) == ["a"]
    finally:
        await other.aclose()


async def test_every_card_response_carries_bookmarked(auth_client, container):
    item = await store(container, "a")
    container.live_search = FakeLive([item])
    before = (await auth_client.get("/api/v1/feed")).json()["items"][0]
    assert before["bookmarked"] is False
    await save(auth_client, "a")

    feed = (await auth_client.get("/api/v1/feed")).json()["items"][0]
    search = (await auth_client.get("/api/v1/search", params={"q": "transformer"})).json()
    web = (await auth_client.post("/api/v1/search/web", params={"q": "x1"}, headers=HEADERS)).json()
    detail = (await auth_client.get("/api/v1/items/a")).json()["item"]
    for card in (feed, search["items"][0], web["items"][0], detail):
        assert card["bookmarked"] is True


async def test_web_search_items_can_be_saved(auth_client, container):
    await store(container, "w", origin="web")
    assert (await save(auth_client, "w")).status_code == 200
    assert await saved_ids(auth_client) == ["w"]


async def test_bookmark_errors(client, container):
    await store(container, "a")
    assert (await client.get("/api/v1/me/bookmarks")).status_code == 401
    assert (await save(client, "a")).status_code == 401
    assert (await client.delete("/api/v1/me/bookmarks/a", headers=HEADERS)).status_code == 401


async def test_unknown_item_and_foreign_origin(auth_client, container):
    await store(container, "a")
    assert (await save(auth_client, "missing")).status_code == 404
    assert (await save(auth_client, "")).status_code == 422
    posted = await auth_client.post("/api/v1/me/bookmarks", json={"item_id": "a"}, headers=EVIL)
    assert posted.status_code == 403
    assert (await auth_client.delete("/api/v1/me/bookmarks/a", headers=EVIL)).status_code == 403
