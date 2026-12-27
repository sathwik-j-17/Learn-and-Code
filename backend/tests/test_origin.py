"""Items stored by a reader's web search (origin "web") are searchable but stay out of the feed."""

from httpx import AsyncClient

from app.application.ingest import store_item
from app.core.container import AppContainer
from app.domain.entities import CollectedItem
from app.domain.enums import SourceType


def _item(title: str, url: str) -> CollectedItem:
    return CollectedItem(
        source_name="Hacker News",
        source_type=SourceType.HACKER_NEWS,
        title=title,
        url=url,
        extracted_content="A discussion about quantised inference kernels.",
    )


async def test_web_items_are_stored_but_not_in_the_recent_pool(container: AppContainer):
    repo = container.raw_items
    web, _ = await store_item(repo, _item("Kernels for web", "https://a.example/1"), origin="web")
    kept, _ = await store_item(repo, _item("Kernels collected", "https://a.example/2"))
    assert (web.origin, kept.origin) == ("web", "collected")
    assert [r.id for r in await repo.list_recent(50)] == [kept.id]
    assert (await repo.get(web.id)).title == "Kernels for web"
    found = {r.id for r in await repo.search("kernels", 10)}
    assert web.id in found  # still searchable


async def test_scheduled_collection_promotes_a_web_item_into_the_feed(container: AppContainer):
    repo = container.raw_items
    web, created = await store_item(repo, _item("Kernels", "https://a.example/3"), origin="web")
    assert created and await repo.list_recent(50) == []
    again, created = await store_item(repo, _item("Kernels", "https://a.example/3"))
    assert not created and again.id == web.id and again.origin == "collected"
    assert [r.id for r in await repo.list_recent(50)] == [web.id]
    # The other direction never demotes: a web search finding a collected item changes nothing.
    await store_item(repo, _item("Kernels", "https://a.example/3"), origin="web")
    assert (await repo.get(web.id)).origin == "collected"


async def test_feed_leaves_out_web_items_and_search_labels_them(
    auth_client: AsyncClient, container: AppContainer
):
    repo = container.raw_items
    await store_item(repo, _item("Zebrafish kernels", "https://a.example/4"), origin="web")
    feed = (await auth_client.get("/api/v1/feed", params={"limit": 50})).json()
    assert all("Zebrafish" not in i["title"] for i in feed["items"])
    found = (await auth_client.get("/api/v1/search", params={"q": "zebrafish"})).json()
    assert [i["origin"] for i in found["items"]] == ["web"]
