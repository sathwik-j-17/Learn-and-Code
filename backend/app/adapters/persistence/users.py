"""User and session persistence (Mongo + in-memory)."""

from uuid import uuid4

from beanie import PydanticObjectId

from app.adapters.persistence.documents import SessionDocument, UserDocument
from app.domain.entities import utc_now
from app.domain.user import Session, User, UserRole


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


def _session_from_doc(doc: SessionDocument) -> Session:
    return Session(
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


class MongoSessionRepository:
    async def create(self, session: Session) -> Session:
        doc = SessionDocument(
            user_id=session.user_id,
            token_hash=session.token_hash,
            expires_at=session.expires_at,
            created_at=session.created_at,
            revoked_at=session.revoked_at,
        )
        if session.id:
            try:
                doc.id = PydanticObjectId(session.id)
            except Exception:  # noqa: BLE001
                pass
        await doc.insert()
        return _session_from_doc(doc)

    async def get_by_token_hash(self, token_hash: str) -> Session | None:
        doc = await SessionDocument.find_one(SessionDocument.token_hash == token_hash)
        return _session_from_doc(doc) if doc else None

    async def revoke(self, session_id: str) -> None:
        try:
            oid = PydanticObjectId(session_id)
        except Exception:  # noqa: BLE001
            return
        doc = await SessionDocument.get(oid)
        if doc is None or doc.revoked_at is not None:
            return
        doc.revoked_at = utc_now()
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


class InMemorySessionRepository:
    def __init__(self) -> None:
        self._sessions: dict[str, Session] = {}
        self._by_hash: dict[str, str] = {}

    async def create(self, session: Session) -> Session:
        session_id = session.id or str(uuid4())
        stored = Session(
            id=session_id,
            user_id=session.user_id,
            token_hash=session.token_hash,
            expires_at=session.expires_at,
            created_at=session.created_at,
            revoked_at=session.revoked_at,
        )
        self._sessions[session_id] = stored
        self._by_hash[session.token_hash] = session_id
        return stored

    async def get_by_token_hash(self, token_hash: str) -> Session | None:
        session_id = self._by_hash.get(token_hash)
        return self._sessions.get(session_id) if session_id else None

    async def revoke(self, session_id: str) -> None:
        session = self._sessions.get(session_id)
        if session is None or session.revoked_at is not None:
            return
        session.revoked_at = utc_now()
