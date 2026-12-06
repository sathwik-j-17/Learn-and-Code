import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_health(client: AsyncClient):
    response = await client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["use_mock_llm"] is True
    assert body["llm_provider"] == "mock"


@pytest.mark.asyncio
async def test_pipeline_and_feed(client: AsyncClient):
    empty = await client.get("/api/v1/feed")
    assert empty.status_code == 200
    assert empty.json()["count"] == 0

    run = await client.post("/api/v1/pipeline/run")
    assert run.status_code == 200
    payload = run.json()
    assert payload["total_explained"] == 4
    assert payload["ok"] is True

    feed = await client.get("/api/v1/feed")
    assert feed.status_code == 200
    data = feed.json()
    assert data["count"] == 4
    first = data["items"][0]
    assert "title" in first
    assert "summary_30s" in first
    assert "why_it_matters" in first
    assert first["rank_score"] >= data["items"][-1]["rank_score"]

    detail = await client.get(f"/api/v1/discoveries/{first['id']}")
    assert detail.status_code == 200
    assert detail.json()["id"] == first["id"]


@pytest.mark.asyncio
async def test_discovery_not_found(client: AsyncClient):
    response = await client.get("/api/v1/discoveries/missing")
    assert response.status_code == 404
