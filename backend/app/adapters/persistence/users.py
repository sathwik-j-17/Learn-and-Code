"""User and refresh-token persistence (Mongo + in-memory)."""

from uuid import uuid4

from beanie import PydanticObjectId

from app.adapters.persistence.documents import RefreshTokenDocument, UserDocument
from app.domain.entities import utc_now
from app.domain.user import RefreshToken, User, UserRole


def _user_from_doc(doc: UserDocument) -> User:
    return User(
        id=str(doc.id),
        email=doc.email,
        password_hash=doc.password_hash,
        display_name=doc.display_name,
        role=UserRole(doc.role),
        disabled=doc.disabled,
        prefs=dict(doc.prefs or {}),
        created_at=doc.created_at,
        updated_at=doc.updated_at,
    )


def _refresh_from_doc(doc: RefreshTokenDocument) -> RefreshToken:
    return RefreshToken(
        id=str(doc.id),
        user_id=doc.user_id,
        token_hash=doc.token_hash,
        expires_at=doc.expires_at,
        created_at=doc.created_at,
        revoked_at=doc.revoked_at,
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
            except Exception:  # noqa: BLE001 - keep generated id when not ObjectId-shaped
                pass
        await doc.insert()
        return _user_from_doc(doc)

    async def get(self, user_id: str) -> User | None:
        try:
            oid = PydanticObjectId(user_id)
        except Exception:  # noqa: BLE001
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
            except Exception:  # noqa: BLE001
                pass
        await doc.insert()
        return _refresh_from_doc(doc)

    async def get_by_token_hash(self, token_hash: str) -> RefreshToken | None:
        doc = await RefreshTokenDocument.find_one(RefreshTokenDocument.token_hash == token_hash)
        return _refresh_from_doc(doc) if doc else None

    async def revoke(self, token_id: str) -> None:
        try:
            oid = PydanticObjectId(token_id)
        except Exception:  # noqa: BLE001
            return
        doc = await RefreshTokenDocument.get(oid)
        if doc is None or doc.revoked_at is not None:
            return
        doc.revoked_at = utc_now()
        await doc.save()

    async def revoke_all_for_user(self, user_id: str) -> None:
        now = utc_now()
        async for doc in RefreshTokenDocument.find(
            RefreshTokenDocument.user_id == user_id,
            RefreshTokenDocument.revoked_at == None,  # noqa: E711
        ):
            doc.revoked_at = now
            await doc.save()


class InMemoryUserRepository:
    def __init__(self) -> None:
        self._users: dict[str, User] = {}
        self._by_email: dict[str, str] = {}

    async def create(self, user: User) -> User:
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
