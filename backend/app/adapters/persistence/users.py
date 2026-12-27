"""User and refresh-token persistence (Mongo + in-memory)."""

from datetime import datetime
from uuid import uuid4

from beanie import PydanticObjectId
from bson.errors import InvalidId
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from app.adapters.persistence.documents import RefreshTokenDocument, UserDocument
from app.adapters.persistence.mappers import aware_utc, aware_utc_optional
from app.domain.entities import utc_now
from app.domain.errors import DuplicateEmailError
from app.domain.user import RefreshToken, User, UserRole

_OBJECT_ID_ERRORS = (InvalidId, ValueError, TypeError)


def _user_from_doc(doc: UserDocument) -> User:
    return User(
        id=str(doc.id),
        email=doc.email,
        password_hash=doc.password_hash,
        display_name=doc.display_name,
        role=UserRole(doc.role),
        disabled=doc.disabled,
        prefs=dict(doc.prefs or {}),
        created_at=aware_utc(doc.created_at),
        updated_at=aware_utc(doc.updated_at),
    )


def _refresh_from_doc(doc: RefreshTokenDocument) -> RefreshToken:
    return RefreshToken(
        id=str(doc.id),
        user_id=doc.user_id,
        token_hash=doc.token_hash,
        expires_at=aware_utc(doc.expires_at),
        created_at=aware_utc(doc.created_at),
        revoked_at=aware_utc_optional(doc.revoked_at),
    )


def _refresh_from_raw(doc: dict) -> RefreshToken:
    return RefreshToken(
        id=str(doc["_id"]),
        user_id=doc["user_id"],
        token_hash=doc["token_hash"],
        expires_at=aware_utc(doc["expires_at"]),
        created_at=aware_utc(doc["created_at"]),
        revoked_at=aware_utc_optional(doc.get("revoked_at")),
    )


class MongoUserRepository:
    async def create(self, user: User) -> User:
        doc = UserDocument(
            email=user.email,
            password_hash=user.password_hash,
            display_name=user.display_name,
            role=user.role.value,
            disabled=user.disabled,
            prefs=user.prefs,
            created_at=user.created_at,
            updated_at=user.updated_at,
        )
        if user.id:
            try:
                doc.id = PydanticObjectId(user.id)
            except _OBJECT_ID_ERRORS:
                pass
        try:
            await doc.insert()
        except DuplicateKeyError as exc:
            raise DuplicateEmailError(user.email) from exc
        return _user_from_doc(doc)

    async def get(self, user_id: str) -> User | None:
        try:
            oid = PydanticObjectId(user_id)
        except _OBJECT_ID_ERRORS:
            return None
        doc = await UserDocument.get(oid)
        return _user_from_doc(doc) if doc else None

    async def find_by_email(self, email: str) -> User | None:
        doc = await UserDocument.find_one(UserDocument.email == email)
        return _user_from_doc(doc) if doc else None


class MongoRefreshTokenRepository:
    async def create(self, token: RefreshToken) -> RefreshToken:
        doc = RefreshTokenDocument(
            user_id=token.user_id,
            token_hash=token.token_hash,
            expires_at=token.expires_at,
            created_at=token.created_at,
            revoked_at=token.revoked_at,
        )
        if token.id:
            try:
                doc.id = PydanticObjectId(token.id)
            except _OBJECT_ID_ERRORS:
                pass
        await doc.insert()
        return _refresh_from_doc(doc)

    async def get_by_token_hash(self, token_hash: str) -> RefreshToken | None:
        doc = await RefreshTokenDocument.find_one(RefreshTokenDocument.token_hash == token_hash)
        return _refresh_from_doc(doc) if doc else None

    async def consume(self, token_hash: str, now: datetime) -> RefreshToken | None:
        raw = await RefreshTokenDocument.get_pymongo_collection().find_one_and_update(
            {
                "token_hash": token_hash,
                "revoked_at": None,
                "expires_at": {"$gt": now},
            },
            {"$set": {"revoked_at": now}},
            return_document=ReturnDocument.BEFORE,
        )
        return _refresh_from_raw(raw) if raw else None

    async def revoke(self, token_id: str) -> None:
        try:
            oid = PydanticObjectId(token_id)
        except _OBJECT_ID_ERRORS:
            return
        doc = await RefreshTokenDocument.get(oid)
        if doc is None or doc.revoked_at is not None:
            return
        doc.revoked_at = utc_now()
        await doc.save()

    async def revoke_all_for_user(self, user_id: str) -> None:
        now = utc_now()
        await RefreshTokenDocument.get_pymongo_collection().update_many(
            {"user_id": user_id, "revoked_at": None},
            {"$set": {"revoked_at": now}},
        )


class InMemoryUserRepository:
    def __init__(self) -> None:
        self._users: dict[str, User] = {}
        self._by_email: dict[str, str] = {}

    async def create(self, user: User) -> User:
        if user.email in self._by_email:
            raise DuplicateEmailError(user.email)
        user_id = user.id or str(uuid4())
        stored = User(
            id=user_id,
            email=user.email,
            password_hash=user.password_hash,
            display_name=user.display_name,
            role=user.role,
            disabled=user.disabled,
            prefs=dict(user.prefs),
            created_at=user.created_at,
            updated_at=user.updated_at,
        )
        self._users[user_id] = stored
        self._by_email[user.email] = user_id
        return stored

    async def get(self, user_id: str) -> User | None:
        return self._users.get(user_id)

    async def find_by_email(self, email: str) -> User | None:
        user_id = self._by_email.get(email)
        return self._users.get(user_id) if user_id else None


class InMemoryRefreshTokenRepository:
    def __init__(self) -> None:
        self._tokens: dict[str, RefreshToken] = {}
        self._by_hash: dict[str, str] = {}

    async def create(self, token: RefreshToken) -> RefreshToken:
        token_id = token.id or str(uuid4())
        stored = RefreshToken(
            id=token_id,
            user_id=token.user_id,
            token_hash=token.token_hash,
            expires_at=token.expires_at,
            created_at=token.created_at,
            revoked_at=token.revoked_at,
        )
        self._tokens[token_id] = stored
        self._by_hash[token.token_hash] = token_id
        return stored

    async def get_by_token_hash(self, token_hash: str) -> RefreshToken | None:
        token_id = self._by_hash.get(token_hash)
        return self._tokens.get(token_id) if token_id else None

    async def consume(self, token_hash: str, now: datetime) -> RefreshToken | None:
        token_id = self._by_hash.get(token_hash)
        token = self._tokens.get(token_id) if token_id else None
        if token is None or token.revoked_at is not None:
            return None
        expires_at = aware_utc(token.expires_at)
        if expires_at <= aware_utc(now):
            return None
        token.revoked_at = aware_utc(now)
        return token

    async def revoke(self, token_id: str) -> None:
        token = self._tokens.get(token_id)
        if token is None or token.revoked_at is not None:
            return
        token.revoked_at = utc_now()

    async def revoke_all_for_user(self, user_id: str) -> None:
        now = utc_now()
        for token in self._tokens.values():
            if token.user_id == user_id and token.revoked_at is None:
                token.revoked_at = now
