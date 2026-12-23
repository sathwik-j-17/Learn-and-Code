"""V2 Layer-1 auth: register, login, refresh, logout, resolve current user."""

from dataclasses import dataclass
from datetime import timedelta
from uuid import uuid4

from app.adapters.auth import (
    hash_password,
    hash_refresh_token,
    new_refresh_token,
    verify_password,
)
from app.domain.entities import utc_now
from app.domain.ports import RefreshTokenRepository, TokenService, UserRepository
from app.domain.user import PublicUser, RefreshToken, TokenPair, User, UserRole

INVALID_CREDENTIALS = "Invalid email or password"
EMAIL_TAKEN = "Email already registered"
PASSWORD_TOO_SHORT = "Password is too short"
ACCOUNT_DISABLED = "Account is disabled"
INVALID_REFRESH = "Invalid refresh token"
# Real Argon2id hash so missing emails still run verify (timing). Not used for any account.
_DUMMY_PASSWORD_HASH = hash_password("__not_a_real_user_password__")


class AuthError(Exception):
    """Application-level auth failure with a safe public message."""

    def __init__(self, message: str, *, conflict: bool = False, unauthorized: bool = False) -> None:
        super().__init__(message)
        self.message = message
        self.conflict = conflict
        self.unauthorized = unauthorized


def normalize_email(email: str) -> str:
    return email.strip().lower()


@dataclass
class AuthService:
    users: UserRepository
    refresh_tokens: RefreshTokenRepository
    tokens: TokenService
    refresh_ttl_days: int = 14
    password_min_length: int = 10

    async def register(
        self, email: str, password: str, display_name: str
    ) -> tuple[PublicUser, TokenPair]:
        email_norm = normalize_email(email)
        if not email_norm or "@" not in email_norm:
            raise AuthError("Enter a valid email address")
        if len(password) < self.password_min_length:
            raise AuthError(f"{PASSWORD_TOO_SHORT} (min {self.password_min_length})")
        name = display_name.strip() or email_norm.split("@", 1)[0]
        if await self.users.find_by_email(email_norm) is not None:
            raise AuthError(EMAIL_TAKEN, conflict=True)

        now = utc_now()
        user = User(
            id=str(uuid4()),
            email=email_norm,
            password_hash=hash_password(password),
            display_name=name,
            role=UserRole.USER,
            created_at=now,
            updated_at=now,
        )
        user = await self.users.create(user)
        pair = await self._issue_pair(user)
        return PublicUser.from_user(user), pair

    async def login(self, email: str, password: str) -> tuple[PublicUser, TokenPair]:
        email_norm = normalize_email(email)
        user = await self.users.find_by_email(email_norm) if email_norm else None
        stored_hash = user.password_hash if user is not None else _DUMMY_PASSWORD_HASH
        ok = verify_password(stored_hash, password)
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
        row = await self.refresh_tokens.get_by_token_hash(hash_refresh_token(raw_refresh))
        if row is None or row.revoked_at is not None or row.expires_at <= utc_now():
            raise AuthError(INVALID_REFRESH, unauthorized=True)
        user = await self.users.get(row.user_id)
        if user is None or user.disabled:
            await self.refresh_tokens.revoke(row.id)
            raise AuthError(INVALID_REFRESH, unauthorized=True)
        await self.refresh_tokens.revoke(row.id)
        pair = await self._issue_pair(user)
        return PublicUser.from_user(user), pair

    async def logout(self, raw_refresh: str | None) -> None:
        if not raw_refresh:
            return
        row = await self.refresh_tokens.get_by_token_hash(hash_refresh_token(raw_refresh))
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

    async def _issue_pair(self, user: User) -> TokenPair:
        access = self.tokens.issue_access_token(user.id, user.role.value)
        raw_refresh = new_refresh_token()
        now = utc_now()
        await self.refresh_tokens.create(
            RefreshToken(
                id=str(uuid4()),
                user_id=user.id,
                token_hash=hash_refresh_token(raw_refresh),
                expires_at=now + timedelta(days=self.refresh_ttl_days),
                created_at=now,
            )
        )
        return TokenPair(access_token=access, refresh_token=raw_refresh)
