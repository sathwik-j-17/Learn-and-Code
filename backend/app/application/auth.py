"""V2 Layer-1 auth: register, login, refresh, logout, resolve current user."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import NoReturn
from uuid import uuid4

from app.domain.entities import utc_now
from app.domain.errors import DuplicateEmailError
from app.domain.ports import (
    PasswordHasher,
    RefreshTokenCodec,
    RefreshTokenRepository,
    TokenService,
    UserRepository,
)
from app.domain.user import PublicUser, RefreshToken, TokenPair, User, UserRole

INVALID_CREDENTIALS = "Invalid email or password"
EMAIL_TAKEN = "Email already registered"
PASSWORD_TOO_SHORT = "Password is too short"
ACCOUNT_DISABLED = "Account is disabled"
INVALID_REFRESH = "Invalid refresh token"
INVALID_EMAIL = "Enter a valid email address"
# Dummy plaintext used only to keep unknown-email login on the same Argon2 path.
_DUMMY_PASSWORD = "__not_a_real_user_password__"


class AuthError(Exception):
    """Application-level auth failure with a safe public message."""

    def __init__(self, message: str, *, conflict: bool = False, unauthorized: bool = False) -> None:
        super().__init__(message)
        self.message = message
        self.conflict = conflict
        self.unauthorized = unauthorized


def normalize_email(email: str) -> str:
    return email.strip().lower()


def is_valid_email(email: str) -> bool:
    if email.count("@") != 1:
        return False
    local, domain = email.split("@", 1)
    return bool(local) and bool(domain) and " " not in email


@dataclass
class AuthService:
    users: UserRepository
    refresh_tokens: RefreshTokenRepository
    tokens: TokenService
    passwords: PasswordHasher
    refresh_codec: RefreshTokenCodec
    refresh_ttl_days: int = 14
    password_min_length: int = 10
    refresh_reuse_grace_seconds: int = 30
    _dummy_password_hash: str = field(init=False, repr=False)

    def __post_init__(self) -> None:
        self._dummy_password_hash = self.passwords.hash(_DUMMY_PASSWORD)

    async def register(
        self, email: str, password: str, display_name: str
    ) -> tuple[PublicUser, TokenPair]:
        email_norm = normalize_email(email)
        if not is_valid_email(email_norm):
            raise AuthError(INVALID_EMAIL)
        if len(password) < self.password_min_length:
            raise AuthError(f"{PASSWORD_TOO_SHORT} (min {self.password_min_length})")
        name = display_name.strip() or email_norm.split("@", 1)[0]
        if await self.users.find_by_email(email_norm) is not None:
            raise AuthError(EMAIL_TAKEN, conflict=True)

        now = utc_now()
        user = User(
            id=str(uuid4()),
            email=email_norm,
            password_hash=await asyncio.to_thread(self.passwords.hash, password),
            display_name=name,
            role=UserRole.USER,
            created_at=now,
            updated_at=now,
        )
        try:
            user = await self.users.create(user)
        except DuplicateEmailError:
            raise AuthError(EMAIL_TAKEN, conflict=True) from None
        pair = await self._issue_pair(user)
        return PublicUser.from_user(user), pair

    async def login(self, email: str, password: str) -> tuple[PublicUser, TokenPair]:
        email_norm = normalize_email(email)
        user = await self.users.find_by_email(email_norm) if email_norm else None
        stored_hash = user.password_hash if user is not None else self._dummy_password_hash
        ok = await asyncio.to_thread(self.passwords.verify, stored_hash, password)
        if user is None or not ok:
            raise AuthError(INVALID_CREDENTIALS, unauthorized=True)
        if user.disabled:
            raise AuthError(ACCOUNT_DISABLED, unauthorized=True)
        pair = await self._issue_pair(user)
        return PublicUser.from_user(user), pair

    async def refresh(self, raw_refresh: str | None) -> tuple[PublicUser, TokenPair]:
        """Validate the refresh cookie, rotate it, and mint a new access JWT."""
        if not raw_refresh:
            raise AuthError(INVALID_REFRESH, unauthorized=True)
        token_hash = self.refresh_codec.hash_token(raw_refresh)
        now = utc_now()
        row = await self.refresh_tokens.consume(token_hash, now)
        if row is None:
            await self._reject_unusable_refresh(token_hash, now)
        user = await self.users.get(row.user_id)
        if user is None or user.disabled:
            await self.refresh_tokens.revoke_all_for_user(row.user_id)
            raise AuthError(INVALID_REFRESH, unauthorized=True)
        pair = await self._issue_pair(user)
        return PublicUser.from_user(user), pair

    async def logout(self, raw_refresh: str | None) -> None:
        if not raw_refresh:
            return
        token_hash = self.refresh_codec.hash_token(raw_refresh)
        row = await self.refresh_tokens.get_by_token_hash(token_hash)
        if row is not None and row.revoked_at is None:
            await self.refresh_tokens.revoke(row.id)

    async def get_current_user(self, access_token: str | None) -> PublicUser | None:
        if not access_token:
            return None
        claims = self.tokens.verify_access_token(access_token)
        if claims is None:
            return None
        user = await self.users.get(claims.user_id)
        if user is None or user.disabled:
            return None
        return PublicUser.from_user(user)

    async def _reject_unusable_refresh(self, token_hash: str, now: datetime) -> NoReturn:
        existing = await self.refresh_tokens.get_by_token_hash(token_hash)
        if existing is not None and existing.revoked_at is not None:
            revoked_at = existing.revoked_at
            grace = timedelta(seconds=self.refresh_reuse_grace_seconds)
            if now - revoked_at > grace:
                await self.refresh_tokens.revoke_all_for_user(existing.user_id)
        raise AuthError(INVALID_REFRESH, unauthorized=True)

    async def _issue_pair(self, user: User) -> TokenPair:
        access = self.tokens.issue_access_token(user.id, user.role.value)
        raw_refresh = self.refresh_codec.new_token()
        now = utc_now()
        await self.refresh_tokens.create(
            RefreshToken(
                id=str(uuid4()),
                user_id=user.id,
                token_hash=self.refresh_codec.hash_token(raw_refresh),
                expires_at=now + timedelta(days=self.refresh_ttl_days),
                created_at=now,
            )
        )
        return TokenPair(access_token=access, refresh_token=raw_refresh)
