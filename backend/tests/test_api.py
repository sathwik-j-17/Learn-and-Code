import pytest
from httpx import AsyncClient

from app.adapters.llm import MockLlmClient
from app.domain.errors import LlmRateLimitedError


@pytest.mark.asyncio
async def test_health(client: AsyncClient):
    response = await client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["use_mock_llm"] is True
    assert body["llm_provider"] == "mock"


@pytest.mark.asyncio
async def test_pipeline_stores_raw_feed_without_llm(client: AsyncClient, container):
    empty = await client.get("/api/v1/feed")
    assert empty.status_code == 200
    assert empty.json()["count"] == 0

    run = await client.post("/api/v1/pipeline/run")
    assert run.status_code == 200
    payload = run.json()
    assert payload["total_created"] == 4
    assert payload["ok"] is True
    assert container.llm.explain_calls == 0  # no LLM at ingest

    feed = await client.get("/api/v1/feed")
    assert feed.status_code == 200
    data = feed.json()
    assert data["count"] == 4
    first = data["items"][0]
    assert first["title"]
    assert first["snippet"]
    assert first["url"].startswith("https://")
    assert first["summary_status"] == "none"
    assert "summary_30s" not in first
    assert first["rank_score"] >= data["items"][-1]["rank_score"]

    detail = await client.get(f"/api/v1/items/{first['id']}")
    assert detail.status_code == 200
    assert detail.json()["item"]["id"] == first["id"]
    assert detail.json()["summary"] is None


@pytest.mark.asyncio
async def test_summarize_generates_once_then_caches(client: AsyncClient, container):
    await client.post("/api/v1/pipeline/run")
    item_id = (await client.get("/api/v1/feed")).json()["items"][0]["id"]

    first = await client.post(f"/api/v1/items/{item_id}/summarize")
    assert first.status_code == 200
    body = first.json()
    assert body["cached"] is False
    assert body["summary"]["summary_30s"]
    assert len(body["summary"]["key_points"]) == 3
    assert body["summary"]["use_it_if"] and body["summary"]["kind"]
    assert container.llm.explain_calls == 1

    second = await client.post(f"/api/v1/items/{item_id}/summarize")
    assert second.status_code == 200
    assert second.json()["cached"] is True
    assert second.json()["summary"]["id"] == body["summary"]["id"]
    assert container.llm.explain_calls == 1  # cache hit, no new LLM call

    detail = (await client.get(f"/api/v1/items/{item_id}")).json()
    assert detail["item"]["summary_status"] == "ready"
    assert detail["summary"]["id"] == body["summary"]["id"]

    by_discovery = await client.get(f"/api/v1/discoveries/{body['summary']['id']}")
    assert by_discovery.status_code == 200


@pytest.mark.asyncio
async def test_feed_sections(client: AsyncClient):
    await client.post("/api/v1/pipeline/run")
    hub = await client.get("/api/v1/feed", params={"section": "hub"})
    assert hub.status_code == 200
    assert hub.json()["count"] == 0  # stubs are all "news"
    bad = await client.get("/api/v1/feed", params={"section": "nope"})
    assert bad.status_code == 422


@pytest.mark.asyncio
async def test_feed_items_carry_a_kind_and_can_be_filtered_by_it(client: AsyncClient):
    await client.post("/api/v1/pipeline/run")
    everything = (await client.get("/api/v1/feed", params={"limit": 100})).json()["items"]
    kinds = {i["kind"] for i in everything}
    assert {"repo", "news", "discussion"} <= kinds
    assert all(i["kind"] == "repo" for i in everything if i["source_type"] == "github_trending")

    repos = (await client.get("/api/v1/feed", params={"kind": "repo"})).json()
    assert repos["count"] > 0 and {i["kind"] for i in repos["items"]} == {"repo"}
    assert repos["section"] is None  # kind replaces the section filter

    several = (await client.get("/api/v1/feed", params={"kind": "news, discussion"})).json()
    assert {i["kind"] for i in several["items"]} == {"news", "discussion"}

    assert (await client.get("/api/v1/feed", params={"kind": "model"})).json()["count"] == 0
    assert (await client.get("/api/v1/feed", params={"kind": "nope"})).status_code == 422


@pytest.mark.asyncio
async def test_not_found(client: AsyncClient):
    assert (await client.get("/api/v1/discoveries/missing")).status_code == 404
    assert (await client.get("/api/v1/items/missing")).status_code == 404
    assert (await client.post("/api/v1/items/missing/summarize")).status_code == 404


class _RateLimitedLlm(MockLlmClient):
    async def explain(self, item):  # noqa: ANN001, ANN201
        raise RuntimeError("All LLM providers failed") from LlmRateLimitedError(
            "tokens per minute", retry_after=4.0
        )


@pytest.mark.asyncio
async def test_summarize_rate_limit_is_503_with_retry_after_and_item_stays_usable(
    client: AsyncClient, container
):
    """Regression: a provider 429 used to surface as a dead-end 502 and mark the item failed."""
    await client.post("/api/v1/pipeline/run")
    item_id = (await client.get("/api/v1/feed")).json()["items"][0]["id"]
    good_llm = container.llm
    container.llm = _RateLimitedLlm()

    busy = await client.post(f"/api/v1/items/{item_id}/summarize")
    assert busy.status_code == 503
    assert busy.headers["retry-after"] == "5"
    assert "busy" in busy.json()["detail"].lower()
    after = (await client.get(f"/api/v1/items/{item_id}")).json()["item"]
    assert after["summary_status"] == "none"  # not marked failed: it is a transient limit

    container.llm = good_llm
    ok = await client.post(f"/api/v1/items/{item_id}/summarize")
    assert ok.status_code == 200
    assert ok.json()["summary"]["summary_30s"]


@pytest.mark.asyncio
async def test_feed_cards_carry_tier_zero_fields(client: AsyncClient):
    await client.post("/api/v1/pipeline/run")
    items = (await client.get("/api/v1/feed")).json()["items"]
    assert items
    for item in items:
        assert item["read_minutes"] >= 1
        assert len(item["card_tags"]) <= 3
        assert len(item["tldr"].split()) <= 26


@pytest.mark.asyncio
async def test_deep_dive_endpoint(client: AsyncClient, container):
    await client.post("/api/v1/pipeline/run")
    item_id = (await client.get("/api/v1/feed")).json()["items"][0]["id"]

    early = await client.post(f"/api/v1/items/{item_id}/deep-dive")
    assert early.status_code == 409  # no summary yet

    await client.post(f"/api/v1/items/{item_id}/summarize")
    first = await client.post(f"/api/v1/items/{item_id}/deep-dive")
    assert first.status_code == 200
    assert first.json()["cached"] is False and first.json()["deep_dive"]
    second = await client.post(f"/api/v1/items/{item_id}/deep-dive")
    assert second.json()["cached"] is True
    assert second.json()["deep_dive"] == first.json()["deep_dive"]
    assert container.llm.chat_calls == 1

    detail = (await client.get(f"/api/v1/items/{item_id}")).json()
    assert detail["summary"]["deep_dive"] == first.json()["deep_dive"]
    assert (await client.post("/api/v1/items/nope/deep-dive")).status_code == 404
