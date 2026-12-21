"""V2 Layer-1 auth: register, login, logout, session cookie, rate limits."""

import pytest
from httpx import AsyncClient

from app.adapters.auth import hash_password, verify_password
from app.adapters.ratelimit import SlidingWindowRateLimiter
from app.application.auth import AuthError
from app.core.container import AppContainer
from app.domain.entities import utc_now
from app.domain.user import User, UserRole


def test_password_hash_roundtrip():
    hashed = hash_password("correct-horse-battery")
    assert hashed != "correct-horse-battery"
    assert verify_password(hashed, "correct-horse-battery")
    assert not verify_password(hashed, "wrong-password")


@pytest.mark.asyncio
async def test_register_login_me_logout(client: AsyncClient):
    headers = {"Origin": "http://test"}
    reg = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "Ada@Example.com",
            "password": "long-enough-password",
            "display_name": "Ada",
        },
        headers=headers,
    )
    assert reg.status_code == 200, reg.text
    body = reg.json()
    assert body["email"] == "ada@example.com"
    assert body["display_name"] == "Ada"
    assert body["role"] == "user"
    assert "password" not in body and "password_hash" not in body
    assert "radar_session" in reg.cookies

    me = await client.get("/api/v1/me")
    assert me.status_code == 200
    assert me.json()["email"] == "ada@example.com"

    out = await client.post("/api/v1/auth/logout", headers=headers)
    assert out.status_code == 200
    assert out.json() == {"ok": True}

    me2 = await client.get("/api/v1/me")
    assert me2.status_code == 401


@pytest.mark.asyncio
async def test_login_wrong_password(client: AsyncClient):
    headers = {"Origin": "http://test"}
    await client.post(
        "/api/v1/auth/register",
        json={
            "email": "bob@example.com",
            "password": "long-enough-password",
            "display_name": "Bob",
        },
        headers=headers,
    )
    await client.post("/api/v1/auth/logout", headers=headers)

    bad = await client.post(
        "/api/v1/auth/login",
        json={"email": "bob@example.com", "password": "not-the-password"},
        headers=headers,
    )
    assert bad.status_code == 401
    assert bad.json()["detail"] == "Invalid email or password"


@pytest.mark.asyncio
async def test_duplicate_email_conflict(client: AsyncClient):
    headers = {"Origin": "http://test"}
    payload = {
        "email": "dup@example.com",
        "password": "long-enough-password",
        "display_name": "One",
    }
    first = await client.post("/api/v1/auth/register", json=payload, headers=headers)
    assert first.status_code == 200
    again = await client.post("/api/v1/auth/register", json=payload, headers=headers)
    assert again.status_code == 409
    assert again.json()["detail"] == "Email already registered"


@pytest.mark.asyncio
async def test_short_password_rejected(client: AsyncClient):
    headers = {"Origin": "http://test"}
    res = await client.post(
        "/api/v1/auth/register",
        json={"email": "short@example.com", "password": "short", "display_name": "S"},
        headers=headers,
    )
    assert res.status_code == 400
    assert "too short" in res.json()["detail"].lower()


@pytest.mark.asyncio
async def test_feed_still_works_without_cookie(client: AsyncClient):
    res = await client.get("/api/v1/feed?limit=5&section=news")
    assert res.status_code == 200
    assert "items" in res.json()


@pytest.mark.asyncio
async def test_auth_rate_limit(client: AsyncClient, container: AppContainer):
    container.auth_limiter = SlidingWindowRateLimiter([(2, 60)])
    headers = {"Origin": "http://test"}
    for i in range(2):
        res = await client.post(
            "/api/v1/auth/login",
            json={"email": f"x{i}@example.com", "password": "wrong-password-xx"},
            headers=headers,
        )
        assert res.status_code == 401
    limited = await client.post(
        "/api/v1/auth/login",
        json={"email": "x2@example.com", "password": "wrong-password-xx"},
        headers=headers,
    )
    assert limited.status_code == 429


@pytest.mark.asyncio
async def test_forbidden_origin(client: AsyncClient):
    res = await client.post(
        "/api/v1/auth/login",
        json={"email": "a@example.com", "password": "long-enough-password"},
        headers={"Origin": "https://evil.example"},
    )
    assert res.status_code == 403


@pytest.mark.asyncio
async def test_disabled_user_rejected(container: AppContainer):
    auth = container.auth()
    user = User(
        id="u1",
        email="off@example.com",
        password_hash=hash_password("long-enough-password"),
        display_name="Off",
        role=UserRole.USER,
        disabled=True,
        created_at=utc_now(),
        updated_at=utc_now(),
    )
    await container.users.create(user)
    with pytest.raises(AuthError, match="disabled"):
        await auth.login("off@example.com", "long-enough-password")
