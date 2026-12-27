"""Request-scoped dependency helpers."""

from typing import Annotated

from fastapi import Depends, HTTPException, Request

from app.core.container import AppContainer
from app.domain.user import PublicUser


def get_container(request: Request) -> AppContainer:
    return request.app.state.container


def client_key(request: Request) -> str:
    settings = get_container(request).settings
    if settings.trust_proxy_headers:
        forwarded = request.headers.get("x-forwarded-for", "")
        if forwarded:
            return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def rate_limit_keys(request: Request, user: PublicUser | None = None) -> list[str]:
    """IP always; user id too once the caller is known."""
    keys = [f"ip:{client_key(request)}"]
    if user is not None:
        keys.append(f"user:{user.id}")
    return keys


def _first_header(request: Request, name: str) -> str:
    value = request.headers.get(name, "")
    return value.split(",")[0].strip()


def request_origin(request: Request) -> str | None:
    """Browser origin of this request, using forwarded scheme/host behind a trusted proxy."""
    settings = get_container(request).settings
    host = request.headers.get("host")
    scheme = request.url.scheme
    if settings.trust_proxy_headers:
        host = _first_header(request, "x-forwarded-host") or host
        scheme = _first_header(request, "x-forwarded-proto") or scheme
    if not host:
        return None
    return f"{scheme}://{host}".rstrip("/")


def check_origin(request: Request) -> None:
    """Reject cross-site cookie POSTs whose Origin is neither same-origin nor CORS-allowed."""
    origin = request.headers.get("origin")
    if not origin:
        return
    origin = origin.rstrip("/")
    allowed = get_container(request).settings.cors_origin_list
    own = request_origin(request)
    if origin in allowed or (own is not None and origin == own):
        return
    raise HTTPException(status_code=403, detail="Origin not allowed")


async def get_optional_user(request: Request) -> PublicUser | None:
    container = get_container(request)
    access = request.cookies.get(container.settings.access_cookie_name)
    return await container.auth().get_current_user(access)


async def require_user(
    user: Annotated[PublicUser | None, Depends(get_optional_user)],
) -> PublicUser:
    if user is None:
        raise HTTPException(status_code=401, detail="Not authenticated")
    return user


OptionalUser = Annotated[PublicUser | None, Depends(get_optional_user)]
CurrentUser = Annotated[PublicUser, Depends(require_user)]
