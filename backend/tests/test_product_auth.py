"""Slice 1: product routes require a session; auth, health and pipeline stay separate."""

import pytest
from httpx import AsyncClient

from app.core.container import AppContainer

HEADERS = {"Origin": "http://test"}

PRODUCT_GETS = [
    "/api/v1/me",
    "/api/v1/feed",
    "/api/v1/search?q=radar",
    "/api/v1/search/web/quota",
    "/api/v1/items/missing",
    "/api/v1/items/missing/related",
    "/api/v1/discoveries/missing",
    "/api/v1/chat/threads",
    "/api/v1/chat/threads/missing",
]

PRODUCT_POSTS = [
    ("/api/v1/search/web?q=radar", None),
    ("/api/v1/items/missing/summarize", None),
    ("/api/v1/items/missing/deep-dive", None),
    (
        "/api/v1/items/missing/chat",
        {"messages": [{"role": "user", "content": "What is this?"}]},
    ),
    ("/api/v1/chat", {"messages": [{"role": "user", "content": "What is LoRA?"}]}),
    ("/api/v1/chat/threads", {"mode": "library"}),
    ("/api/v1/chat/threads/missing/messages", {"content": "What is LoRA?"}),
    ("/api/v1/ask/paper", {"query": "1706.03762"}),
    ("/api/v1/ask/concept", {"concept": "MCP"}),
]


@pytest.mark.asyncio
async def test_product_routes_return_401_without_a_cookie(client: AsyncClient):
    for path in PRODUCT_GETS:
        response = await client.get(path)
        assert response.status_code == 401, path
        assert response.json() == {"detail": "Not authenticated"}
    for path, body in PRODUCT_POSTS:
        response = await client.post(path, json=body, headers=HEADERS)
        assert response.status_code == 401, path
        assert response.json() == {"detail": "Not authenticated"}


@pytest.mark.asyncio
async def test_product_routes_work_after_login(auth_client: AsyncClient):
    feed = await auth_client.get("/api/v1/feed")
    assert feed.status_code == 200
    assert "items" in feed.json()
    search = await auth_client.get("/api/v1/search", params={"q": "radar"})
    assert search.status_code == 200
    quota = await auth_client.get("/api/v1/search/web/quota")
    assert quota.status_code == 200
    me = await auth_client.get("/api/v1/me")
    assert me.status_code == 200
    assert me.json()["email"] == "reader@example.com"


@pytest.mark.asyncio
async def test_health_and_login_stay_public(client: AsyncClient):
    health = await client.get("/health")
    assert health.status_code == 200
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "nobody@example.com", "password": "long-enough-password"},
        headers=HEADERS,
    )
    assert login.status_code == 401
    assert login.json()["detail"] == "Invalid email or password"


@pytest.mark.asyncio
async def test_foreign_origin_on_product_post_returns_403(auth_client: AsyncClient):
    response = await auth_client.post(
        "/api/v1/chat",
        json={"messages": [{"role": "user", "content": "What is LoRA?"}]},
        headers={"Origin": "https://evil.example"},
    )
    assert response.status_code == 403
    assert response.json()["detail"] == "Origin not allowed"


@pytest.mark.asyncio
async def test_disabled_user_cannot_use_product_routes(
    auth_client: AsyncClient, container: AppContainer
):
    me = (await auth_client.get("/api/v1/me")).json()
    stored = await container.users.get(me["id"])
    assert stored is not None
    stored.disabled = True
    feed = await auth_client.get("/api/v1/feed")
    assert feed.status_code == 401
    assert feed.json() == {"detail": "Not authenticated"}
    chat = await auth_client.post(
        "/api/v1/chat",
        json={"messages": [{"role": "user", "content": "What is LoRA?"}]},
        headers=HEADERS,
    )
    assert chat.status_code == 401


@pytest.mark.asyncio
async def test_pipeline_stays_on_the_operator_token(client: AsyncClient, container: AppContainer):
    container.settings.pipeline_token = "s3cret"
    denied = await client.post("/api/v1/pipeline/run")
    assert denied.status_code == 401
    assert denied.json()["detail"] == "Missing or invalid X-Pipeline-Token"
    ok = await client.post("/api/v1/pipeline/run", headers={"X-Pipeline-Token": "s3cret"})
    assert ok.status_code == 200
