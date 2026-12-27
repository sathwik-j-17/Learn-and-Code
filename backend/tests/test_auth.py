"""V2 Layer-1 auth: JWT access, rotating refresh, logout, rate limits."""

import asyncio
import os
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import jwt
import pytest
from httpx import AsyncClient
from pydantic import ValidationError
from pymongo import AsyncMongoClient

from app.adapters.auth import JwtTokenService, hash_password, verify_password
from app.adapters.auth.jwt_tokens import ALGORITHM
from app.adapters.persistence.users import _refresh_from_doc
from app.adapters.ratelimit import SlidingWindowRateLimiter
from app.application.auth import AuthError
from app.core.container import AppContainer
from app.core.settings import DEV_JWT_SECRET, Settings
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

    missing_exp = jwt.encode(
        {"sub": "user-1", "role": "user", "iat": utc_now()},
        "test-jwt-secret-value-for-unit-tests",
        algorithm=ALGORITHM,
    )
    assert tokens.verify_access_token(missing_exp) is None


def test_refresh_mapping_makes_mongo_datetimes_aware():
    naive = datetime(2026, 12, 24, 12, 0, 0)
    doc = SimpleNamespace(
        id="tok1",
        user_id="u1",
        token_hash="abc",
        expires_at=naive + timedelta(days=1),
        created_at=naive,
        revoked_at=None,
    )
    row = _refresh_from_doc(doc)  # type: ignore[arg-type]
    assert row.expires_at.tzinfo is not None
    assert row.created_at.tzinfo == timezone.utc
    assert row.revoked_at is None
    # The production bug was comparing this naive value with aware utc_now().
    assert (row.expires_at <= utc_now()) in {True, False}


def test_production_settings_reject_default_jwt_and_insecure_cookies():
    with pytest.raises(ValidationError):
        Settings(
            app_env="production",
            jwt_secret=DEV_JWT_SECRET,
            session_cookie_secure=True,
        )
    with pytest.raises(ValidationError):
        Settings(
            app_env="production",
            jwt_secret="a" * 32,
            session_cookie_secure=False,
        )
    ok = Settings(
        app_env="production",
        jwt_secret="a" * 32,
        session_cookie_secure=True,
    )
    assert ok.is_production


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

    # Immediate reuse is treated as a concurrent race: 401 without clearing the winner.
    client.cookies.set("radar_refresh", old_refresh or "")
    reused = await client.post("/api/v1/auth/refresh", headers=HEADERS)
    assert reused.status_code == 401

    # Re-login to get a live refresh, then logout.
    client.cookies.clear()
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
async def test_invalid_email_rejected(client: AsyncClient):
    for email in ("@", "a@", "@example.com", "not-an-email"):
        res = await client.post(
            "/api/v1/auth/register",
            json={"email": email, "password": "long-enough-password", "display_name": "X"},
            headers=HEADERS,
        )
        assert res.status_code in {400, 422}, email


@pytest.mark.asyncio
async def test_feed_requires_a_session_cookie(client: AsyncClient):
    res = await client.get("/api/v1/feed?limit=5&section=news")
    assert res.status_code == 401
    assert res.json() == {"detail": "Not authenticated"}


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
async def test_refresh_uses_separate_rate_limit(client: AsyncClient, container: AppContainer):
    container.auth_limiter = SlidingWindowRateLimiter([(1, 60)])
    container.auth_refresh_limiter = SlidingWindowRateLimiter([(2, 60)])
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "nobody@example.com", "password": "wrong-password-xx"},
        headers=HEADERS,
    )
    assert login.status_code == 401
    blocked_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "nobody@example.com", "password": "wrong-password-xx"},
        headers=HEADERS,
    )
    assert blocked_login.status_code == 429
    refresh = await client.post("/api/v1/auth/refresh", headers=HEADERS)
    assert refresh.status_code == 401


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
async def test_forwarded_https_origin_allowed(client: AsyncClient, container: AppContainer):
    container.settings.trust_proxy_headers = True
    res = await client.post(
        "/api/v1/auth/login",
        json={"email": "a@example.com", "password": "long-enough-password"},
        headers={
            "Origin": "https://radar.example",
            "Host": "internal:8000",
            "X-Forwarded-Proto": "https",
            "X-Forwarded-Host": "radar.example",
        },
    )
    assert res.status_code == 401
    assert res.json()["detail"] != "Origin not allowed"


@pytest.mark.asyncio
async def test_logout_works_without_access_cookie(client: AsyncClient):
    await client.post(
        "/api/v1/auth/register",
        json={
            "email": "logout@example.com",
            "password": "long-enough-password",
            "display_name": "Logout",
        },
        headers=HEADERS,
    )
    client.cookies.delete("radar_access")
    out = await client.post("/api/v1/auth/logout", headers=HEADERS)
    assert out.status_code == 200
    assert (await client.post("/api/v1/auth/refresh", headers=HEADERS)).status_code == 401


@pytest.mark.asyncio
async def test_auth_policy(client: AsyncClient):
    res = await client.get("/api/v1/auth/policy")
    assert res.status_code == 200
    assert res.json()["password_min_length"] == 10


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


@pytest.mark.asyncio
async def test_concurrent_refresh_allows_only_one_winner(container: AppContainer):
    auth = container.auth()
    _user, pair = await auth.register("race@example.com", "long-enough-password", "Race")
    results = await asyncio.gather(
        auth.refresh(pair.refresh_token),
        auth.refresh(pair.refresh_token),
        return_exceptions=True,
    )
    winners = [item for item in results if not isinstance(item, Exception)]
    losers = [item for item in results if isinstance(item, AuthError)]
    assert len(winners) == 1
    assert len(losers) == 1
    # Grace window: the winner's new refresh token still works.
    _public, winner_pair = winners[0]
    await auth.refresh(winner_pair.refresh_token)


@pytest.mark.asyncio
async def test_refresh_reuse_after_grace_revokes_family(container: AppContainer):
    auth = container.auth()
    _user, pair = await auth.register("reuse@example.com", "long-enough-password", "Reuse")
    _public, rotated = await auth.refresh(pair.refresh_token)
    stored = await container.refresh_tokens.get_by_token_hash(
        auth.refresh_codec.hash_token(pair.refresh_token)
    )
    assert stored is not None
    stored.revoked_at = utc_now() - timedelta(minutes=5)
    with pytest.raises(AuthError, match="Invalid refresh"):
        await auth.refresh(pair.refresh_token)
    with pytest.raises(AuthError, match="Invalid refresh"):
        await auth.refresh(rotated.refresh_token)


async def _mongo_uri_if_available() -> str | None:
    candidates = [
        os.environ.get("AUTH_TEST_MONGO_URI", ""),
        "mongodb://127.0.0.1:27017",
        Settings().mongodb_uri,
    ]
    seen: set[str] = set()
    for uri in candidates:
        if not uri or uri in seen:
            continue
        seen.add(uri)
        mongo = AsyncMongoClient(uri, serverSelectionTimeoutMS=8000)
        try:
            await mongo.admin.command("ping")
            return uri
        except Exception:
            continue
        finally:
            await mongo.close()
    return None


@pytest.mark.asyncio
async def test_mongo_refresh_roundtrip_with_naive_datetimes():
    uri = await _mongo_uri_if_available()
    if uri is None:
        pytest.skip("MongoDB is not available for auth persistence checks")
    mongo = AsyncMongoClient(uri, serverSelectionTimeoutMS=8000)

    from app.adapters.auth.tokens import hash_refresh_token, new_refresh_token
    from app.adapters.persistence.users import MongoRefreshTokenRepository, MongoUserRepository
    from app.core.database import init_db
    from app.core.settings import Settings as AppSettings
    from app.domain.user import RefreshToken

    db_name = Settings().mongodb_db
    settings = AppSettings(mongodb_uri=uri, mongodb_db=db_name, jwt_secret="x" * 32)
    app_client = await init_db(settings)
    email = f"mongo-{utc_now().timestamp()}@example.com"
    user_id = ""
    try:
        users = MongoUserRepository()
        tokens = MongoRefreshTokenRepository()
        now = utc_now()
        user = await users.create(
            User(
                id="",
                email=email,
                password_hash=hash_password("long-enough-password"),
                display_name="Mongo",
                role=UserRole.USER,
                created_at=now,
                updated_at=now,
            )
        )
        user_id = user.id
        loaded = await users.get(user.id)
        assert loaded is not None
        assert loaded.created_at.tzinfo is not None

        raw = new_refresh_token()
        created = await tokens.create(
            RefreshToken(
                id="",
                user_id=user.id,
                token_hash=hash_refresh_token(raw),
                expires_at=now + timedelta(days=1),
                created_at=now,
            )
        )
        row = await tokens.get_by_token_hash(hash_refresh_token(raw))
        assert row is not None
        assert row.expires_at.tzinfo is not None
        consumed = await tokens.consume(hash_refresh_token(raw), utc_now())
        assert consumed is not None
        assert consumed.id == created.id
        assert await tokens.consume(hash_refresh_token(raw), utc_now()) is None
    finally:
        from app.adapters.persistence.documents import RefreshTokenDocument, UserDocument

        if user_id:
            await RefreshTokenDocument.find(RefreshTokenDocument.user_id == user_id).delete()
        await UserDocument.find(UserDocument.email == email).delete()
        await app_client.close()
        await mongo.close()
