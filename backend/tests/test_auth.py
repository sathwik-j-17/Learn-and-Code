"""V2 Layer-1 auth: JWT access, rotating refresh, logout, rate limits."""

from datetime import timedelta

import jwt
import pytest
from httpx import AsyncClient

from app.adapters.auth import JwtTokenService, hash_password, verify_password
from app.adapters.auth.jwt_tokens import ALGORITHM
from app.adapters.ratelimit import SlidingWindowRateLimiter
from app.application.auth import AuthError
from app.core.container import AppContainer
from app.domain.entities import utc_now
from app.domain.user import User, UserRole

HEADERS = {"Origin": "http://test"}


def test_password_hash_roundtrip():
    hashed = hash_password("correct-horse-battery")
    assert hashed != "correct-horse-battery"
    assert verify_password(hashed, "correct-horse-battery")
    assert not verify_password(hashed, "wrong-password")


def test_jwt_issue_verify_and_expired():
    tokens = JwtTokenService("test-jwt-secret-value-for-unit-tests", access_ttl_minutes=30)
    raw = tokens.issue_access_token("user-1", "user")
    claims = tokens.verify_access_token(raw)
    assert claims is not None
    assert claims.user_id == "user-1"
    assert claims.role == "user"

    expired = jwt.encode(
        {
            "sub": "user-1",
            "role": "user",
            "iat": utc_now() - timedelta(hours=2),
            "exp": utc_now() - timedelta(hours=1),
        },
        "test-jwt-secret-value-for-unit-tests",
        algorithm=ALGORITHM,
    )
    assert tokens.verify_access_token(expired) is None
    assert tokens.verify_access_token("not-a-jwt") is None


@pytest.mark.asyncio
async def test_register_login_me_refresh_logout(client: AsyncClient):
    reg = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "Ada@Example.com",
            "password": "long-enough-password",
            "display_name": "Ada",
        },
        headers=HEADERS,
    )
    assert reg.status_code == 200, reg.text
    body = reg.json()
    assert body["email"] == "ada@example.com"
    assert body["display_name"] == "Ada"
    assert body["role"] == "user"
    assert "password" not in body and "password_hash" not in body
    assert "radar_access" in reg.cookies
    assert "radar_refresh" in reg.cookies

    me = await client.get("/api/v1/me")
    assert me.status_code == 200
    assert me.json()["email"] == "ada@example.com"

    # Simulate access expiry: drop access cookie, refresh, then /me works again.
    old_refresh = client.cookies.get("radar_refresh")
    client.cookies.delete("radar_access")
    assert (await client.get("/api/v1/me")).status_code == 401
    refreshed = await client.post("/api/v1/auth/refresh", headers=HEADERS)
    assert refreshed.status_code == 200, refreshed.text
    assert "radar_access" in refreshed.cookies
    assert client.cookies.get("radar_refresh") != old_refresh
    assert (await client.get("/api/v1/me")).status_code == 200

    # Old refresh must not work after rotation.
    client.cookies.set("radar_refresh", old_refresh or "")
    reused = await client.post("/api/v1/auth/refresh", headers=HEADERS)
    assert reused.status_code == 401

    # Re-login to get a live refresh, then logout.
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "ada@example.com", "password": "long-enough-password"},
        headers=HEADERS,
    )
    assert login.status_code == 200
    out = await client.post("/api/v1/auth/logout", headers=HEADERS)
    assert out.status_code == 200
    assert out.json() == {"ok": True}
    assert (await client.get("/api/v1/me")).status_code == 401
    assert (await client.post("/api/v1/auth/refresh", headers=HEADERS)).status_code == 401


@pytest.mark.asyncio
async def test_login_wrong_password(client: AsyncClient):
    await client.post(
        "/api/v1/auth/register",
        json={
            "email": "bob@example.com",
            "password": "long-enough-password",
            "display_name": "Bob",
        },
        headers=HEADERS,
    )
    await client.post("/api/v1/auth/logout", headers=HEADERS)

    bad = await client.post(
        "/api/v1/auth/login",
        json={"email": "bob@example.com", "password": "not-the-password"},
        headers=HEADERS,
    )
    assert bad.status_code == 401
    assert bad.json()["detail"] == "Invalid email or password"


@pytest.mark.asyncio
async def test_duplicate_email_conflict(client: AsyncClient):
    payload = {
        "email": "dup@example.com",
        "password": "long-enough-password",
        "display_name": "One",
    }
    first = await client.post("/api/v1/auth/register", json=payload, headers=HEADERS)
    assert first.status_code == 200
    again = await client.post("/api/v1/auth/register", json=payload, headers=HEADERS)
    assert again.status_code == 409
    assert again.json()["detail"] == "Email already registered"


@pytest.mark.asyncio
async def test_short_password_rejected(client: AsyncClient):
    res = await client.post(
        "/api/v1/auth/register",
        json={"email": "short@example.com", "password": "short", "display_name": "S"},
        headers=HEADERS,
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
    for i in range(2):
        res = await client.post(
            "/api/v1/auth/login",
            json={"email": f"x{i}@example.com", "password": "wrong-password-xx"},
            headers=HEADERS,
        )
        assert res.status_code == 401
    limited = await client.post(
        "/api/v1/auth/login",
        json={"email": "x2@example.com", "password": "wrong-password-xx"},
        headers=HEADERS,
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
async def test_same_origin_cookie_post_allowed(client: AsyncClient):
    res = await client.post(
        "http://127.0.0.1:8000/api/v1/auth/login",
        json={"email": "a@example.com", "password": "long-enough-password"},
        headers={"Origin": "http://127.0.0.1:8000"},
    )
    assert res.status_code == 401
    assert res.json()["detail"] != "Origin not allowed"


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


@pytest.mark.asyncio
async def test_refresh_rejects_revoked(container: AppContainer):
    auth = container.auth()
    _user, pair = await auth.register("rot@example.com", "long-enough-password", "Rot")
    await auth.logout(pair.refresh_token)
    with pytest.raises(AuthError, match="Invalid refresh"):
        await auth.refresh(pair.refresh_token)
