"""Request-scoped dependency helpers."""

from typing import Annotated

from fastapi import Depends, HTTPException, Request

from app.core.container import AppContainer
from app.domain.user import PublicUser


def get_container(request: Request) -> AppContainer:
    return request.app.state.container


async def get_optional_user(request: Request) -> PublicUser | None:
    container = get_container(request)
    raw = request.cookies.get(container.settings.session_cookie_name)
    return await container.auth().get_current_user(raw)


async def require_user(
    user: Annotated[PublicUser | None, Depends(get_optional_user)],
) -> PublicUser:
    if user is None:
        raise HTTPException(status_code=401, detail="Not authenticated")
    return user


OptionalUser = Annotated[PublicUser | None, Depends(get_optional_user)]
CurrentUser = Annotated[PublicUser, Depends(require_user)]
