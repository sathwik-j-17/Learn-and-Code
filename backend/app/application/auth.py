"""V2 Layer-1 auth use cases: register, login, logout, resolve current user."""

from dataclasses import dataclass
from datetime import timedelta
from uuid import uuid4

from app.adapters.auth import (
    hash_password,
    hash_session_token,
    new_session_token,
    verify_password,
)
from app.domain.entities import utc_now
from app.domain.ports import SessionRepository, UserRepository
from app.domain.user import PublicUser, Session, User, UserRole

INVALID_CREDENTIALS = "Invalid email or password"
EMAIL_TAKEN = "Email already registered"
PASSWORD_TOO_SHORT = "Password is too short"
ACCOUNT_DISABLED = "Account is disabled"
# Real Argon2id hash so missing emails still run verify (timing). Not used for any account.
_DUMMY_PASSWORD_HASH = hash_password("__not_a_real_user_password__")


class AuthError(Exception):
    """Application-level auth failure with a safe public message."""

    def __init__(self, message: str, *, conflict: bool = False) -> None:
        super().__init__(message)
        self.message = message
        self.conflict = conflict


def normalize_email(email: str) -> str:
    return email.strip().lower()


@dataclass
class AuthService:
    users: UserRepository
    sessions: SessionRepository
    session_ttl_days: int = 14
    password_min_length: int = 10

    async def register(
        self, email: str, password: str, display_name: str
    ) -> tuple[PublicUser, str]:
        """Create a user and session. Returns (public user, raw session token)."""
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
        raw_token = await self._create_session(user.id)
        return PublicUser.from_user(user), raw_token

    async def login(self, email: str, password: str) -> tuple[PublicUser, str]:
        """Verify credentials and open a session. Returns (public user, raw session token)."""
        email_norm = normalize_email(email)
        user = await self.users.find_by_email(email_norm) if email_norm else None
        # Always run verify so timing does not leak whether the email exists.
        stored_hash = user.password_hash if user is not None else _DUMMY_PASSWORD_HASH
        ok = verify_password(stored_hash, password)
        if user is None or not ok:
            raise AuthError(INVALID_CREDENTIALS)
        if user.disabled:
            raise AuthError(ACCOUNT_DISABLED)
        raw_token = await self._create_session(user.id)
        return PublicUser.from_user(user), raw_token

    async def logout(self, raw_token: str | None) -> None:
        if not raw_token:
            return
        session = await self.sessions.get_by_token_hash(hash_session_token(raw_token))
        if session is not None and session.revoked_at is None:
            await self.sessions.revoke(session.id)

    async def get_current_user(self, raw_token: str | None) -> PublicUser | None:
        if not raw_token:
            return None
        session = await self.sessions.get_by_token_hash(hash_session_token(raw_token))
        if session is None or session.revoked_at is not None:
            return None
        if session.expires_at <= utc_now():
            await self.sessions.revoke(session.id)
            return None
        user = await self.users.get(session.user_id)
        if user is None or user.disabled:
            return None
        return PublicUser.from_user(user)

    async def _create_session(self, user_id: str) -> str:
        raw = new_session_token()
        now = utc_now()
        session = Session(
            id=str(uuid4()),
            user_id=user_id,
            token_hash=hash_session_token(raw),
            expires_at=now + timedelta(days=self.session_ttl_days),
            created_at=now,
        )
        await self.sessions.create(session)
        return raw
