"""Slice 4: private thumbs and the small feed nudge."""

from datetime import timedelta

import pytest

from app.adapters.ranking import CompositeRanker, PersonalRanker, personal_score
from app.application.list_feed import ListFeed
from app.domain.entities import utc_now
from app.domain.enums import SourceType
from tests.test_bookmarks import EVIL, HEADERS, FakeLive, save, second_user, store


def _url(item_id: str) -> str:
    return f"/api/v1/me/items/{item_id}/feedback"


async def vote(client, item_id: str, value):  # noqa: ANN001, ANN201
    return await client.put(_url(item_id), json={"value": value}, headers=HEADERS)


async def feed(client) -> list[dict]:  # noqa: ANN001
    return (await client.get("/api/v1/feed")).json()["items"]


async def near_tie(container) -> None:  # noqa: ANN001
    now = utc_now()
    await store(container, "first", collected_at=now)
    await store(container, "second", collected_at=now - timedelta(minutes=30))


def test_feedback_boost_math():
    base = 0.5
    assert personal_score(base, 0) == base
    assert personal_score(base, 1) == pytest.approx(0.54)
    assert personal_score(base, -1) == pytest.approx(0.44)
    assert personal_score(0.99, 1) == 1.0
    assert personal_score(0.0, -1) == 0.0


async def test_personal_ranker_orders_up_none_down(container):
    now = utc_now()
    items = [await store(container, i, collected_at=now) for i in ("down", "none", "up")]
    ranker = PersonalRanker(CompositeRanker(), {"up": 1, "down": -1})
    assert [item.id for item, _ in ranker.rank(items)] == ["up", "none", "down"]


async def test_caps_still_apply_after_the_nudge(container):
    now = utc_now()
    for n in range(4):
        await store(container, f"p{n}", collected_at=now - timedelta(minutes=n))
        await container.feedback().set("u", f"p{n}", 1)
    await store(
        container, "hn", source_type=SourceType.HACKER_NEWS, collected_at=now - timedelta(hours=6)
    )
    listing = ListFeed(container.raw_items, container.ranker, 2, container.feedback_store)
    ids = [i.raw.id for i in await listing.execute(limit=3, user_id="u")]
    assert ids == ["p0", "p1", "hn"]


async def test_set_switch_and_clear(auth_client, container):
    await store(container, "a")
    assert (await vote(auth_client, "a", 1)).json()["value"] == 1
    assert (await feed(auth_client))[0]["feedback"] == 1
    assert (await vote(auth_client, "a", -1)).status_code == 200
    assert (await feed(auth_client))[0]["feedback"] == -1
    for _ in range(2):
        cleared = await auth_client.delete(_url("a"), headers=HEADERS)
        assert cleared.json() == {"ok": True}
    assert (await feed(auth_client))[0]["feedback"] == 0


async def test_vote_moves_only_that_users_feed(app, auth_client, container):
    await near_tie(container)
    assert [i["id"] for i in await feed(auth_client)] == ["first", "second"]
    await vote(auth_client, "first", -1)
    assert [i["id"] for i in await feed(auth_client)] == ["second", "first"]
    other = await second_user(app)
    try:
        theirs = await feed(other)
        assert [i["id"] for i in theirs] == ["first", "second"]
        assert all(i["feedback"] == 0 for i in theirs)
    finally:
        await other.aclose()


async def test_search_and_saved_keep_their_order(auth_client, container):
    await near_tie(container)
    container.live_search = FakeLive([await container.raw_items.get("first")])
    params = {"q": "transformer"}
    found = (await auth_client.get("/api/v1/search", params=params)).json()["items"]
    before = [i["id"] for i in found]
    await save(auth_client, "second")
    await save(auth_client, "first")
    await vote(auth_client, "first", -1)
    await vote(auth_client, "second", 1)

    after = (await auth_client.get("/api/v1/search", params=params)).json()["items"]
    assert [i["id"] for i in after] == before
    assert {i["id"]: i["feedback"] for i in after} == {"first": -1, "second": 1}

    saved = (await auth_client.get("/api/v1/me/bookmarks")).json()["items"]
    assert [(i["id"], i["feedback"]) for i in saved] == [("first", -1), ("second", 1)]
    assert (await save(auth_client, "first")).json()["item"]["feedback"] == -1
    assert (await auth_client.get("/api/v1/items/first")).json()["item"]["feedback"] == -1
    web = await auth_client.post("/api/v1/search/web", params={"q": "x1"}, headers=HEADERS)
    assert web.json()["items"][0]["feedback"] == -1


async def test_feedback_needs_a_session(client):
    assert (await vote(client, "a", 1)).status_code == 401
    assert (await client.delete(_url("a"), headers=HEADERS)).status_code == 401


async def test_feedback_errors(auth_client, container):
    await store(container, "a")
    assert (await vote(auth_client, "missing", 1)).status_code == 404
    for bad in (0, 2, "1", True, 1.5, None):
        assert (await vote(auth_client, "a", bad)).status_code == 422, bad
    assert (await auth_client.put(_url("a"), json={"value": 1}, headers=EVIL)).status_code == 403
    assert (await auth_client.delete(_url("a"), headers=EVIL)).status_code == 403
