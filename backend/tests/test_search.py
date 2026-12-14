from pathlib import Path

import httpx
import pytest
from httpx import AsyncClient

from app.adapters.collectors.http import HttpxFetcher, RateGate
from app.adapters.search import build_live_sources
from app.application.search import LiveSearch

FIXTURES = Path(__file__).parent / "fixtures"


def _mock_upstream(calls: list[str], fail: set[str] | None = None) -> httpx.MockTransport:
    fail = fail or set()

    def handler(request: httpx.Request) -> httpx.Response:
        host = request.url.host
        calls.append(host)
        if host in fail:
            return httpx.Response(503)
        if host == "huggingface.co":
            return httpx.Response(200, text=(FIXTURES / "hf_models.json").read_text())
        if host == "export.arxiv.org":
            return httpx.Response(200, text=(FIXTURES / "arxiv.xml").read_text())
        if host == "hn.algolia.com":
            return httpx.Response(200, text=(FIXTURES / "hn_algolia.json").read_text())
        if host == "api.github.com":
            return httpx.Response(200, text=(FIXTURES / "github_search.json").read_text())
        return httpx.Response(404)

    return httpx.MockTransport(handler)


def _live(container, calls: list[str], fail: set[str] | None = None) -> LiveSearch:
    http = HttpxFetcher(transport=_mock_upstream(calls, fail))
    sources = build_live_sources(http, per_source=3, arxiv_gate=RateGate(0))
    return LiveSearch(sources, container.raw_items, ttl_seconds=600)


async def test_local_search_finds_stored_items_without_external_calls(
    client: AsyncClient, container
):
    calls: list[str] = []
    container.live_search = _live(container, calls)
    await client.post("/api/v1/pipeline/run")
    feed = (await client.get("/api/v1/feed", params={"limit": 50})).json()["items"]
    word = feed[0]["title"].split()[0]
    response = await client.get("/api/v1/search", params={"q": word})
    assert response.status_code == 200
    body = response.json()
    assert body["mode"] == "local" and body["count"] >= 1
    assert feed[0]["id"] in {i["id"] for i in body["items"]}
    assert calls == []  # local search never fetches from the web


async def test_local_search_validates_query(client: AsyncClient):
    assert (await client.get("/api/v1/search", params={"q": "a"})).status_code == 422
    assert (await client.get("/api/v1/search", params={"q": "x" * 201})).status_code == 422


async def test_web_search_fetches_all_sources_stores_and_dedupes(client: AsyncClient, container):
    calls: list[str] = []
    container.live_search = _live(container, calls)
    first = await client.post("/api/v1/search/web", params={"q": "llama"})
    assert first.status_code == 200
    body = first.json()
    assert body["mode"] == "web" and body["cached"] is False and body["count"] > 0
    assert {s["name"] for s in body["sources"]} == {"hf_models", "arxiv", "hacker_news", "github"}
    assert all(s["status"] == "ok" for s in body["sources"])
    assert sorted(set(calls)) == [
        "api.github.com",
        "export.arxiv.org",
        "hn.algolia.com",
        "huggingface.co",
    ]
    stored = await container.raw_items.list_recent(500)
    assert len(stored) == body["count"]
    # Saved items get rules-based keywords and are now found by local search.
    assert any(r.extra.get("keywords") for r in stored)
    local = (await client.get("/api/v1/search", params={"q": stored[0].title.split()[0]})).json()
    assert local["count"] >= 1

    # Same query again: served from the cache, no upstream calls, no new rows.
    calls.clear()
    again = (await client.post("/api/v1/search/web", params={"q": "  LLAMA "})).json()
    assert again["cached"] is True and calls == []
    assert {i["id"] for i in again["items"]} == {i["id"] for i in body["items"]}

    # A different query hitting the same upstream items dedupes like collection.
    await client.post("/api/v1/search/web", params={"q": "llama models"})
    assert len(await container.raw_items.list_recent(500)) == len(stored)


async def test_web_search_reports_failed_sources_and_keeps_the_rest(client: AsyncClient, container):
    calls: list[str] = []
    container.live_search = _live(container, calls, fail={"api.github.com"})
    body = (await client.post("/api/v1/search/web", params={"q": "agents"})).json()
    status = {s["name"]: s["status"] for s in body["sources"]}
    assert status["github"] == "error" and status["hf_models"] == "ok"
    assert body["count"] > 0


async def test_web_search_is_rate_limited_but_cache_hits_are_free(client: AsyncClient, container):
    container.settings.web_search_rate_limit_per_minute = 2
    container.web_search_limiter = None
    container.__post_init__()
    calls: list[str] = []
    container.live_search = _live(container, calls)
    codes = [
        (await client.post("/api/v1/search/web", params={"q": q})).status_code
        for q in ("rag", "lora", "rag", "qdrant")
    ]
    assert codes == [200, 200, 200, 429]  # the repeated "rag" was a cache hit


@pytest.mark.asyncio
async def test_concurrent_identical_queries_share_one_fan_out(container):
    import asyncio

    calls: list[str] = []
    live = _live(container, calls)
    await asyncio.gather(live.execute("mcp"), live.execute("MCP"))
    assert calls.count("hn.algolia.com") == 1
