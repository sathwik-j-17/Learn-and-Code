from pathlib import Path

import httpx
import pytest
from httpx import AsyncClient

from app.adapters.collectors.http import HttpxFetcher, RateGate
from app.adapters.search import build_live_sources
from app.application.search import LiveSearch

FIXTURES = Path(__file__).parent / "fixtures"


def _mock_upstream(
    calls: list[str], fail: set[str] | None = None, urls: list[httpx.URL] | None = None
) -> httpx.MockTransport:
    fail = fail or set()

    def handler(request: httpx.Request) -> httpx.Response:
        host = request.url.host
        calls.append(host)
        if urls is not None:
            urls.append(request.url)
        if host in fail:
            return httpx.Response(503)
        if host == "huggingface.co" and request.url.path == "/api/papers/search":
            return httpx.Response(200, text=(FIXTURES / "hf_daily_papers.json").read_text())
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


def _live(
    container,
    calls: list[str],
    fail: set[str] | None = None,
    urls: list[httpx.URL] | None = None,
) -> LiveSearch:
    http = HttpxFetcher(transport=_mock_upstream(calls, fail, urls))
    sources = build_live_sources(http, per_source=3, arxiv_gate=RateGate(0))
    return LiveSearch(sources, container.raw_items, ttl_seconds=600)


async def test_local_search_finds_stored_items_without_external_calls(
    auth_client: AsyncClient, container
):
    calls: list[str] = []
    container.live_search = _live(container, calls)
    await auth_client.post("/api/v1/pipeline/run")
    feed = (await auth_client.get("/api/v1/feed", params={"limit": 50})).json()["items"]
    word = feed[0]["title"].split()[0]
    response = await auth_client.get("/api/v1/search", params={"q": word})
    assert response.status_code == 200
    body = response.json()
    assert body["mode"] == "local" and body["count"] >= 1
    assert feed[0]["id"] in {i["id"] for i in body["items"]}
    assert calls == []  # local search never fetches from the web


async def test_local_search_validates_query(auth_client: AsyncClient):
    assert (await auth_client.get("/api/v1/search", params={"q": "a"})).status_code == 422
    assert (await auth_client.get("/api/v1/search", params={"q": "x" * 201})).status_code == 422


async def test_web_search_fetches_all_sources_stores_and_dedupes(
    auth_client: AsyncClient, container
):
    calls: list[str] = []
    container.live_search = _live(container, calls)
    first = await auth_client.post("/api/v1/search/web", params={"q": "llama"})
    assert first.status_code == 200
    body = first.json()
    assert body["mode"] == "web" and body["cached"] is False and body["count"] > 0
    assert {s["name"] for s in body["sources"]} == {
        "hf_papers",
        "hf_models",
        "hf_datasets",
        "arxiv",
        "hacker_news",
        "github",
    }
    assert all(s["status"] == "ok" for s in body["sources"])
    assert sorted(set(calls)) == [
        "api.github.com",
        "export.arxiv.org",
        "hn.algolia.com",
        "huggingface.co",
    ]
    stored = list(container.raw_items._items.values())
    assert len(stored) == body["count"]
    assert {i["origin"] for i in body["items"]} == {"web"}
    # Saved items get rules-based keywords and are now found by local search.
    assert any(r.extra.get("keywords") for r in stored)
    word = next(w for w in stored[0].title.split() if len(w) >= 4 and w.isalpha())
    local = (await auth_client.get("/api/v1/search", params={"q": word})).json()
    assert local["count"] >= 1  # web results are searchable after they are stored

    # Same query again: served from the cache, no upstream calls, no new rows.
    calls.clear()
    again = (await auth_client.post("/api/v1/search/web", params={"q": "  LLAMA "})).json()
    assert again["cached"] is True and calls == []
    assert {i["id"] for i in again["items"]} == {i["id"] for i in body["items"]}

    # A different query hitting the same upstream items dedupes like collection.
    await auth_client.post("/api/v1/search/web", params={"q": "llama models"})
    assert len(container.raw_items._items) == len(stored)


async def test_web_search_reports_failed_sources_and_keeps_the_rest(
    auth_client: AsyncClient, container
):
    calls: list[str] = []
    container.live_search = _live(container, calls, fail={"api.github.com"})
    body = (await auth_client.post("/api/v1/search/web", params={"q": "agents"})).json()
    status = {s["name"]: s["status"] for s in body["sources"]}
    assert status["github"] == "error" and status["hf_models"] == "ok"
    assert body["count"] > 0


async def test_web_search_is_rate_limited_but_cache_hits_are_free(
    auth_client: AsyncClient, container
):
    container.settings.web_search_rate_limit_per_minute = 2
    container.web_search_limiter = None
    container.__post_init__()
    calls: list[str] = []
    container.live_search = _live(container, calls)
    codes = [
        (await auth_client.post("/api/v1/search/web", params={"q": q})).status_code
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


async def test_search_explains_how_it_understood_the_query(auth_client: AsyncClient, container):
    await auth_client.post("/api/v1/pipeline/run")
    feed = (await auth_client.get("/api/v1/feed", params={"limit": 50})).json()["items"]
    word = feed[0]["title"].split()[0].strip("-:,.").lower()
    response = await auth_client.get("/api/v1/search", params={"q": f"how does {word} work?"})
    body = response.json()
    assert body["interpreted"]["terms"] == [word]
    assert {"how", "does", "work"} <= set(body["interpreted"]["ignored"])
    assert body["interpreted"]["is_question"] is True
    first = body["items"][0]
    assert word in first["matched"] and first["matched_in"]


async def test_search_filters_by_kind_and_age(auth_client: AsyncClient, container):
    from datetime import timedelta

    from app.domain.entities import RawItemRecord, utc_now
    from app.domain.enums import ProcessingStatus, SourceType

    def record(item_id: str, source: SourceType, days: int) -> RawItemRecord:
        return RawItemRecord(
            id=item_id,
            source_name="s",
            source_type=source,
            title=f"Zebra index {item_id}",
            url=f"https://e.com/{item_id}",
            extracted_content="",
            content_hash=item_id,
            processing_status=ProcessingStatus.COLLECTED,
            collected_at=utc_now() - timedelta(days=days),
        )

    await container.raw_items.save(record("paper-new", SourceType.ARXIV, 1))
    await container.raw_items.save(record("repo-new", SourceType.GITHUB_SEARCH, 1))
    await container.raw_items.save(record("paper-old", SourceType.ARXIV, 400))

    def ids(body):
        return {i["id"] for i in body["items"]}

    everything = (await auth_client.get("/api/v1/search", params={"q": "zebra"})).json()
    assert ids(everything) == {"paper-new", "repo-new", "paper-old"}
    repos = (await auth_client.get("/api/v1/search", params={"q": "zebra", "kind": "repo"})).json()
    assert ids(repos) == {"repo-new"} and repos["interpreted"]["kinds"] == ["repo"]
    recent = (
        await auth_client.get("/api/v1/search", params={"q": "zebra", "since_days": 30})
    ).json()
    assert ids(recent) == {"paper-new", "repo-new"} and recent["interpreted"]["since_days"] == 30
    bad_kind = await auth_client.get("/api/v1/search", params={"q": "zebra", "kind": "nope"})
    assert bad_kind.status_code == 422
    bad_days = await auth_client.get("/api/v1/search", params={"q": "zebra", "since_days": 0})
    assert bad_days.status_code == 422


async def test_search_finds_part_of_a_name(container):
    from app.application.search import LocalSearch
    from app.domain.entities import RawItemRecord, utc_now
    from app.domain.enums import ProcessingStatus, SourceType

    await container.raw_items.save(
        RawItemRecord(
            id="med",
            source_name="HF",
            source_type=SourceType.HF_MODELS,
            title="google/medgemma-2",
            url="https://huggingface.co/google/medgemma-2",
            extracted_content="Medical model.",
            content_hash="m",
            processing_status=ProcessingStatus.COLLECTED,
            collected_at=utc_now(),
        )
    )
    result = await LocalSearch(container.raw_items).execute("gemma")
    assert [h.record.id for h in result.hits] == ["med"]


async def test_filtered_web_requests_select_sources_and_cache_per_kind(auth_client, container):
    calls = []
    container.live_search = _live(container, calls)
    url = "/api/v1/search/web"
    result = (await auth_client.post(url, params={"q": "llama", "kind": "repo"})).json()
    assert calls == ["api.github.com"]
    assert result["items"] and all(i["kind"] == "repo" for i in result["items"])
    calls.clear()
    again = await auth_client.post(url, params={"q": "llama", "kind": "repo", "since_days": 7})
    assert again.json()["cached"] and not calls
    await auth_client.post(url, params={"q": "llama", "kind": "paper"})
    assert "export.arxiv.org" in calls and "api.github.com" not in calls
