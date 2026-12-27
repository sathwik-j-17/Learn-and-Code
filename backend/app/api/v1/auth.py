"""V2 Layer-1 auth: register, login, refresh, logout, me (JWT + refresh cookies)."""

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

from app.adapters.ratelimit import SlidingWindowRateLimiter
from app.api.deps import CurrentUser, check_origin, client_key, get_container
from app.application.auth import AuthError
from app.domain.user import PublicUser, TokenPair

router = APIRouter(tags=["auth"])


class RegisterRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=200)
    display_name: str = Field(default="", max_length=80)


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=200)


class UserOut(BaseModel):
    id: str
    email: str
    display_name: str
    role: str

    @classmethod
    def from_public(cls, user: PublicUser) -> "UserOut":
        return cls(
            id=user.id,
            email=user.email,
            display_name=user.display_name,
            role=user.role,
        )


class AuthPolicyOut(BaseModel):
    password_min_length: int


def _enforce_auth_limit(limiter: SlidingWindowRateLimiter, request: Request) -> None:
    decision = limiter.hit(client_key(request))
    if not decision.allowed:
        raise HTTPException(
            status_code=429,
            detail=f"Too many auth requests. Try again in {decision.retry_after_seconds}s.",
            headers={"Retry-After": str(decision.retry_after_seconds)},
        )


def _cookie_kwargs(request: Request, max_age: int) -> dict:
    settings = get_container(request).settings
    return {
        "httponly": True,
        "secure": settings.session_cookie_secure,
        "samesite": "lax",
        "path": "/",
        "max_age": max_age,
    }


def _set_auth_cookies(response: Response, request: Request, pair: TokenPair) -> None:
    settings = get_container(request).settings
    response.set_cookie(
        key=settings.access_cookie_name,
        value=pair.access_token,
        **_cookie_kwargs(request, settings.jwt_access_ttl_minutes * 60),
    )
    response.set_cookie(
        key=settings.refresh_cookie_name,
        value=pair.refresh_token,
        **_cookie_kwargs(request, settings.refresh_ttl_days * 24 * 3600),
    )


def _clear_auth_cookies(response: Response, request: Request) -> None:
    settings = get_container(request).settings
    for name in (settings.access_cookie_name, settings.refresh_cookie_name):
        response.delete_cookie(
            key=name,
            path="/",
            httponly=True,
            secure=settings.session_cookie_secure,
            samesite="lax",
        )


def _raise_auth(exc: AuthError) -> None:
    if exc.conflict:
        status = 409
    elif exc.unauthorized:
        status = 401
    else:
        status = 400
    raise HTTPException(status_code=status, detail=exc.message) from exc


@router.get("/api/v1/auth/policy", response_model=AuthPolicyOut)
async def auth_policy(request: Request) -> AuthPolicyOut:
    settings = get_container(request).settings
    return AuthPolicyOut(password_min_length=settings.auth_password_min_length)


@router.post("/api/v1/auth/register", response_model=UserOut)
async def register(body: RegisterRequest, request: Request, response: Response) -> UserOut:
    check_origin(request)
    container = get_container(request)
    assert container.auth_limiter is not None
    _enforce_auth_limit(container.auth_limiter, request)
    try:
        user, pair = await container.auth().register(
            body.email, body.password, body.display_name
        )
    except AuthError as exc:
        _raise_auth(exc)
    _set_auth_cookies(response, request, pair)
    return UserOut.from_public(user)


@router.post("/api/v1/auth/login", response_model=UserOut)
async def login(body: LoginRequest, request: Request, response: Response) -> UserOut:
    check_origin(request)
    container = get_container(request)
    assert container.auth_limiter is not None
    _enforce_auth_limit(container.auth_limiter, request)
    try:
        user, pair = await container.auth().login(body.email, body.password)
    except AuthError as exc:
        _raise_auth(exc)
    _set_auth_cookies(response, request, pair)
    return UserOut.from_public(user)


@router.post("/api/v1/auth/refresh", response_model=UserOut)
async def refresh(request: Request, response: Response) -> UserOut:
    check_origin(request)
    container = get_container(request)
    assert container.auth_refresh_limiter is not None
    _enforce_auth_limit(container.auth_refresh_limiter, request)
    raw = request.cookies.get(container.settings.refresh_cookie_name)
    try:
        user, pair = await container.auth().refresh(raw)
    except AuthError as exc:
        _raise_auth(exc)
    _set_auth_cookies(response, request, pair)
    return UserOut.from_public(user)


@router.post("/api/v1/auth/logout")
async def logout(request: Request, response: Response) -> dict[str, bool]:
    check_origin(request)
    container = get_container(request)
    raw = request.cookies.get(container.settings.refresh_cookie_name)
    await container.auth().logout(raw)
    _clear_auth_cookies(response, request)
    return {"ok": True}


@router.get("/api/v1/me", response_model=UserOut)
async def me(user: CurrentUser) -> UserOut:
    return UserOut.from_public(user)
