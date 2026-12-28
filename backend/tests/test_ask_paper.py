"""Slice 5: ask this paper."""

import httpx
import pytest
from fastapi import FastAPI
from httpx import AsyncClient

from app.adapters.collectors import ArxivCollector, HfDailyPapersCollector
from app.adapters.collectors.arxiv import ARXIV_API, fetch_arxiv_by_id
from app.adapters.collectors.http import RateGate
from app.adapters.llm import MockLlmClient
from app.adapters.ratelimit import SlidingWindowRateLimiter
from app.application.ingest import store_item
from app.application.related import parse_arxiv_query
from app.core.container import AppContainer
from tests.test_chat_threads import _second_user
from tests.test_collectors import FakeHttp, fixture_json, fixture_text

HEADERS = {"Origin": "http://test"}
PAPER = "2612.13684"
ATOM = 'xmlns="http://www.w3.org/2005/Atom"'
EMPTY_FEED = f"<feed {ATOM}><title>arXiv Query</title></feed>"
ERROR_FEED = (
    f"<feed {ATOM}><entry><id>http://arxiv.org/api/errors#incorrect_id_format</id>"
    "<title>Error</title><summary>incorrect id format</summary></entry></feed>"
)


@pytest.fixture
def arxiv(container: AppContainer) -> FakeHttp:
    http = FakeHttp({"export.arxiv.org": fixture_text("arxiv.xml")})
    container.http = http
    container.arxiv_gate = RateGate(0)
    return http


async def _ask(client: AsyncClient, query: str = PAPER):
    return await client.post("/api/v1/ask/paper", json={"query": query}, headers=HEADERS)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("1706.03762", "1706.03762"),
        ("  1706.03762v2 ", "1706.03762"),
        ("0704.0001", "0704.0001"),
        ("arXiv:1706.03762", "1706.03762"),
        ("ARXIV: 1706.03762v7", "1706.03762"),
        ("https://arxiv.org/abs/1706.03762", "1706.03762"),
        ("http://arxiv.org/abs/1706.03762v3/", "1706.03762"),
        ("https://arxiv.org/abs/1706.03762?context=cs#top", "1706.03762"),
        ("arxiv.org/abs/1706.03762", "1706.03762"),
        ("https://arxiv.org/pdf/1706.03762.pdf", "1706.03762"),
        ("https://arxiv.org/pdf/1706.03762v2", "1706.03762"),
        ("https://export.arxiv.org/abs/1706.03762", "1706.03762"),
        ("", None),
        ("attention is all you need", None),
        ("hep-th/9901001", None),
        ("1706.03762 and more", None),
        ("https://example.com/abs/1706.03762", None),
        ("https://arxiv.org.evil.com/abs/1706.03762", None),
        ("https://evil.com/?u=arxiv.org/abs/1706.03762", None),
        ("https://arxiv.org@evil.com/abs/1706.03762", None),
        ("https://arxiv.org:8080/abs/1706.03762", None),
        ("ftp://arxiv.org/abs/1706.03762", None),
        ("https://arxiv.org/html/1706.03762", None),
        ("https://huggingface.co/papers/1706.03762", None),
    ],
)
def test_parse_arxiv_query(text, expected):
    assert parse_arxiv_query(text) == expected


async def test_fetch_by_id_only_calls_the_arxiv_api():
    http = FakeHttp({"export.arxiv.org": fixture_text("arxiv.xml")})
    item = await fetch_arxiv_by_id(http, PAPER, RateGate(0))
    assert item is not None and item.external_id == PAPER
    assert http.calls == [(ARXIV_API, {"id_list": PAPER, "max_results": 1})]
    assert await fetch_arxiv_by_id(http, "1706.03762", RateGate(0)) is None
    with pytest.raises(ValueError):
        await fetch_arxiv_by_id(http, "https://evil.com", RateGate(0))


async def test_new_paper_is_stored_summarised_and_gets_a_thread(
    auth_client: AsyncClient, container: AppContainer, arxiv: FakeHttp
):
    response = await _ask(auth_client, f"https://arxiv.org/abs/{PAPER}v1")
    assert response.status_code == 200, response.text
    body = response.json()
    item = body["item"]
    assert body["created"] is True
    assert body["cached"] is False
    assert item["source_type"] == "arxiv"
    assert item["origin"] == "collected"
    assert item["extra"]["arxiv_id"] == PAPER
    assert item["summary_status"] == "ready"
    assert body["summary"]["raw_item_id"] == item["id"]

    feed = (await auth_client.get("/api/v1/feed")).json()["items"]
    assert [i["id"] for i in feed] == [item["id"]]

    me = (await auth_client.get("/api/v1/me")).json()
    thread = await container.chat_thread_store.get(body["thread_id"], me["id"])
    assert thread is not None
    assert thread.mode.value == "paper"
    assert thread.item_id == item["id"]

    again = (await _ask(auth_client, f"arXiv:{PAPER}")).json()
    assert again["item"]["id"] == item["id"]
    assert again["thread_id"] == body["thread_id"]
    assert again["created"] is False
    assert again["cached"] is True
    assert len(arxiv.calls) == 1


async def test_existing_arxiv_item_is_reused(
    auth_client: AsyncClient, container: AppContainer, arxiv: FakeHttp
):
    stored, _ = await store_item(
        container.raw_items, ArxivCollector(arxiv).parse(fixture_text("arxiv.xml"))[0]
    )
    body = (await _ask(auth_client)).json()
    assert body["item"]["id"] == stored.id
    assert body["created"] is False
    assert arxiv.calls == []
    assert len(await container.raw_items.list_recent(10)) == 1


async def test_hf_daily_paper_is_reused_by_arxiv_id(
    auth_client: AsyncClient, container: AppContainer, arxiv: FakeHttp
):
    paper = HfDailyPapersCollector(arxiv).parse(fixture_json("hf_daily_papers.json"))[0]
    stored, _ = await store_item(container.raw_items, paper)
    body = (await _ask(auth_client, paper.external_id)).json()
    assert body["item"]["id"] == stored.id
    assert body["item"]["source_type"] == "hf_daily_papers"
    assert arxiv.calls == []


async def test_web_search_paper_joins_the_feed(
    auth_client: AsyncClient, container: AppContainer, arxiv: FakeHttp
):
    paper = ArxivCollector(arxiv).parse(fixture_text("arxiv.xml"))[0]
    stored, _ = await store_item(container.raw_items, paper, origin="web")
    body = (await _ask(auth_client)).json()
    assert body["item"]["id"] == stored.id
    assert body["item"]["origin"] == "collected"


@pytest.mark.parametrize("feed", [EMPTY_FEED, ERROR_FEED])
async def test_unknown_paper_is_404(
    auth_client: AsyncClient, container: AppContainer, arxiv: FakeHttp, feed: str
):
    arxiv.routes["export.arxiv.org"] = feed
    response = await _ask(auth_client, "9999.99999")
    assert response.status_code == 404
    assert await container.raw_items.list_recent(10) == []


async def test_non_arxiv_url_is_422(auth_client: AsyncClient, arxiv: FakeHttp):
    response = await _ask(auth_client, "https://example.com/paper.pdf")
    assert response.status_code == 422
    assert arxiv.calls == []


async def test_signed_out_is_401(client: AsyncClient):
    assert (await _ask(client)).status_code == 401


async def test_foreign_origin_is_403(auth_client: AsyncClient):
    response = await auth_client.post(
        "/api/v1/ask/paper", json={"query": PAPER}, headers={"Origin": "https://evil.example"}
    )
    assert response.status_code == 403


async def test_rate_limited(auth_client: AsyncClient, container: AppContainer, arxiv: FakeHttp):
    container.summary_limiter = SlidingWindowRateLimiter([(1, 60)])
    assert (await _ask(auth_client)).status_code == 200
    assert (await _ask(auth_client)).status_code == 429


async def test_arxiv_outage_is_502(auth_client: AsyncClient, arxiv: FakeHttp):
    arxiv.routes["export.arxiv.org"] = httpx.ConnectError("down")
    response = await _ask(auth_client)
    assert response.status_code == 502
    assert isinstance(response.json()["detail"], str)


async def test_summary_failure_returns_the_stored_item_id(
    auth_client: AsyncClient, container: AppContainer, arxiv: FakeHttp
):
    class Failing(MockLlmClient):
        async def explain(self, item):  # noqa: ANN001, ANN201
            raise RuntimeError("boom")

    container.llm = Failing()
    response = await _ask(auth_client)
    assert response.status_code == 502
    item_id = response.json()["detail"]["item_id"]
    assert (await auth_client.get(f"/api/v1/items/{item_id}")).status_code == 200


async def test_follow_up_lands_on_the_paper_thread(
    auth_client: AsyncClient, app: FastAPI, arxiv: FakeHttp
):
    body = (await _ask(auth_client)).json()
    thread_id = body["thread_id"]
    reply = await auth_client.post(
        f"/api/v1/chat/threads/{thread_id}/messages",
        json={"content": "What problem does this paper solve?"},
        headers=HEADERS,
    )
    assert reply.status_code == 200, reply.text
    assert reply.json()["mode"] == "paper"
    assert reply.json()["thread_id"] == thread_id
    detail = (await auth_client.get(f"/api/v1/chat/threads/{thread_id}")).json()
    assert len(detail["turns"]) == 1

    # Opening the same card as a post keeps the one conversation.
    post = await auth_client.post(
        "/api/v1/chat/threads",
        json={"mode": "post", "item_id": body["item"]["id"]},
        headers=HEADERS,
    )
    assert post.json()["id"] == thread_id

    other = await _second_user(app)
    try:
        assert (await other.get(f"/api/v1/chat/threads/{thread_id}")).status_code == 404
        theirs = (await _ask(other)).json()
        assert theirs["thread_id"] != thread_id
        assert theirs["item"]["id"] == body["item"]["id"]
    finally:
        await other.aclose()


async def test_paper_thread_needs_a_paper(auth_client: AsyncClient):
    await auth_client.post("/api/v1/pipeline/run")
    items = (await auth_client.get("/api/v1/feed")).json()["items"]
    other = next(i for i in items if i["kind"] != "paper")
    response = await auth_client.post(
        "/api/v1/chat/threads", json={"mode": "paper", "item_id": other["id"]}, headers=HEADERS
    )
    assert response.status_code == 422
