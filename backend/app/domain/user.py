"""User identity for V2 Layer-1 auth (JWT access + refresh tokens)."""

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any

from app.domain.entities import utc_now


class UserRole(str, Enum):
    USER = "user"
    MODERATOR = "moderator"
    ADMIN = "admin"


@dataclass
class User:
    """Persisted account. Never put ``password_hash`` on Discovery documents or API responses."""

    id: str
    email: str
    password_hash: str
    display_name: str
    role: UserRole = UserRole.USER
    disabled: bool = False
    prefs: dict[str, Any] = field(default_factory=dict)
    created_at: datetime = field(default_factory=utc_now)
    updated_at: datetime = field(default_factory=utc_now)


@dataclass
class RefreshToken:
    """Opaque refresh credential. ``token_hash`` is the only stored form of the cookie value."""

    id: str
    user_id: str
    token_hash: str
    expires_at: datetime
    created_at: datetime = field(default_factory=utc_now)
    revoked_at: datetime | None = None


@dataclass(frozen=True)
class AccessClaims:
    """Verified access JWT payload."""

    user_id: str
    role: str


@dataclass(frozen=True)
class TokenPair:
    """Raw tokens issued together. Never persist the raw refresh value."""

    access_token: str
    refresh_token: str


@dataclass(frozen=True)
class PublicUser:
    """Safe user fields for API responses."""

    id: str
    email: str
    display_name: str
    role: str

    @classmethod
    def from_user(cls, user: User) -> "PublicUser":
        return cls(
            id=user.id,
            email=user.email,
            display_name=user.display_name,
            role=user.role.value,
        )
