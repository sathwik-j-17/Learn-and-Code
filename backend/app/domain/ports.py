from collections.abc import Sequence
from datetime import datetime
from typing import Protocol

from app.domain.chat import ChatThread, ChatTurnRecord
from app.domain.entities import (
    ChatMessage,
    ChatReply,
    CollectedItem,
    DiscoveryDraft,
    ExplanationResult,
    IngestRunRecord,
    RankedDiscovery,
    RawItemRecord,
)
from app.domain.enums import ProcessingStatus
from app.domain.personal import Bookmark, ItemFeedback
from app.domain.user import AccessClaims, RefreshToken, User


class Collector(Protocol):
    """Fetches candidate items from a single source."""

    name: str

    async def collect(self) -> Sequence[CollectedItem]:
        ...


class LlmClient(Protocol):
    """Produces grounded structured explanations and grounded chat replies."""

    async def explain(self, item: CollectedItem | RawItemRecord) -> ExplanationResult:
        ...

    async def chat(self, system_prompt: str, messages: Sequence[ChatMessage]) -> ChatReply:
        ...


class Embedder(Protocol):
    """Turns text into unit vectors for meaning-based search (optional: no key, no embedder)."""

    model: str

    @property
    def tag(self) -> str:
        """Model and size: only vectors with the same tag can be compared."""
        ...

    async def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        ...

    async def embed_query(self, text: str) -> list[float]:
        ...


class EmbeddingStore(Protocol):
    """Where item vectors live (a collection of their own, so feed reads never carry them)."""

    async def missing(self, tag: str, window: int, limit: int) -> Sequence[RawItemRecord]:
        """Newest items among the latest `window` that have no vector for `tag` yet."""
        ...

    async def save(self, tag: str, vectors: dict[str, list[float]]) -> None:
        ...

    async def load(self, tag: str, limit: int) -> list[tuple[str, list[float]]]:
        """(item id, vector) for the newest `limit` items that have one."""
        ...


class PromptGuard(Protocol):
    """Second-opinion prompt-injection classifier. None means "could not tell"."""

    async def is_attack(self, text: str) -> bool | None:
        ...


class ArticleFetcher(Protocol):
    """Fetches the readable body text of an article URL (used lazily, on open)."""

    async def fetch_text(self, url: str) -> str:
        ...


class RawItemRepository(Protocol):
    async def find_by_content_hash(self, content_hash: str) -> RawItemRecord | None:
        ...

    async def find_by_url(self, url: str) -> RawItemRecord | None:
        ...

    async def find_by_arxiv_id(self, arxiv_id: str) -> RawItemRecord | None:
        """A stored paper (arXiv or HF Daily Papers) with this base arXiv id."""
        ...

    async def save(self, item: RawItemRecord) -> RawItemRecord:
        ...

    async def update_status(self, item_id: str, status: ProcessingStatus) -> None:
        ...

    async def update_metrics(self, item_id: str, metrics: dict[str, float]) -> None:
        ...

    async def set_full_text(self, item_id: str, full_text: str) -> None:
        ...

    async def set_origin(self, item_id: str, origin: str) -> None:
        ...

    async def get(self, item_id: str) -> RawItemRecord | None:
        ...

    async def get_many(self, item_ids: Sequence[str]) -> Sequence[RawItemRecord]:
        """Items for these ids in one read. Missing ids are left out; order is not kept."""
        ...

    async def list_recent(self, limit: int) -> Sequence[RawItemRecord]:
        """Newest collected items, the pool for the feed and the library chat. Items stored
        by a reader's web search (origin "web") are left out."""
        ...

    async def search(self, query: str, limit: int) -> Sequence[RawItemRecord]:
        """Full-text search over title, keywords, tags and extract (best match first)."""
        ...

    async def search_partial(self, terms: Sequence[str], limit: int) -> Sequence[RawItemRecord]:
        """Items whose title or tags contain any term as part of a word (gemma -> MedGemma).
        Candidates only: the caller ranks them."""
        ...


class DiscoveryRepository(Protocol):
    """Cache of generated explanations, one per raw item."""

    async def save(self, draft: DiscoveryDraft, source_meta: RawItemRecord) -> RankedDiscovery:
        ...

    async def get(self, discovery_id: str) -> RankedDiscovery | None:
        ...

    async def get_by_raw_item(self, raw_item_id: str) -> RankedDiscovery | None:
        ...

    async def list_recent(self, limit: int) -> Sequence[RankedDiscovery]:
        ...

    async def exists_for_raw_item(self, raw_item_id: str) -> bool:
        ...

    async def set_deep_dive(self, discovery_id: str, text: str) -> None:
        """Store the on-request deep dive on an existing summary."""
        ...


class Ranker(Protocol):
    """Scores raw items with cheap signals (no LLM)."""

    def score(self, item: RawItemRecord) -> float:
        ...

    def rank(self, items: Sequence[RawItemRecord]) -> list[tuple[RawItemRecord, float]]:
        ...


class IngestRunRepository(Protocol):
    """History of pipeline runs (newest first when listed)."""

    async def save(self, run: IngestRunRecord) -> None:
        ...

    async def list_recent(self, limit: int) -> Sequence[IngestRunRecord]:
        ...


class UserRepository(Protocol):
    async def create(self, user: User) -> User:
        """Insert a user. Raises ``DuplicateEmailError`` when the email is taken."""
        ...

    async def get(self, user_id: str) -> User | None:
        ...

    async def find_by_email(self, email: str) -> User | None:
        ...


class ChatThreadRepository(Protocol):
    """Per-user conversation metadata. Every read and write filters ``user_id``."""

    async def create(self, thread: ChatThread) -> ChatThread:
        ...

    async def get(self, thread_id: str, user_id: str) -> ChatThread | None:
        ...

    async def list_for_user(
        self,
        user_id: str,
        *,
        mode: str | None = None,
        item_id: str | None = None,
        thread_ids: Sequence[str] | None = None,
        hide_empty: bool = True,
        limit: int = 30,
        cursor: str | None = None,
    ) -> tuple[Sequence[ChatThread], str | None]:
        ...

    async def find_item_thread(
        self, user_id: str, mode: str, item_id: str
    ) -> ChatThread | None:
        ...

    async def record_turn(
        self,
        thread_id: str,
        user_id: str,
        *,
        seq: int,
        title_if_empty: str,
        updated_at: datetime,
    ) -> ChatThread | None:
        """Atomically bump ``last_seq`` and ``updated_at`` after a turn is stored."""
        ...

    async def patch(
        self,
        thread_id: str,
        user_id: str,
        *,
        title: str | None = None,
        pinned: bool | None = None,
    ) -> ChatThread | None:
        ...

    async def save_summary(
        self, thread_id: str, user_id: str, summary: str, through_seq: int
    ) -> None:
        ...

    async def delete(self, thread_id: str, user_id: str) -> bool:
        ...

    async def delete_all_for_user(self, user_id: str) -> list[str]:
        """Delete every thread owned by the user. Returns the deleted ids."""
        ...


class ChatTurnRepository(Protocol):
    """One document per completed turn. Every query filters ``user_id``."""

    async def append(self, turn: ChatTurnRecord) -> ChatTurnRecord:
        ...

    async def find_by_client_id(
        self, thread_id: str, user_id: str, client_id: str
    ) -> ChatTurnRecord | None:
        ...

    async def list_for_thread(
        self,
        thread_id: str,
        user_id: str,
        *,
        before_seq: int | None = None,
        after_seq: int | None = None,
        limit: int | None = None,
    ) -> Sequence[ChatTurnRecord]:
        ...

    async def search_thread_ids(self, user_id: str, query: str) -> Sequence[str]:
        ...

    async def delete_for_thread(self, thread_id: str, user_id: str) -> None:
        ...

    async def delete_for_user(self, user_id: str) -> None:
        ...


class BookmarkRepository(Protocol):
    """Per-user saved items. Every read and write filters ``user_id``."""

    async def add(self, user_id: str, item_id: str, created_at: datetime) -> Bookmark:
        """Save the item, or return the existing bookmark unchanged."""
        ...

    async def list_for_user(self, user_id: str, limit: int) -> Sequence[Bookmark]:
        """Newest bookmark first."""
        ...

    async def saved_ids(self, user_id: str, item_ids: Sequence[str]) -> set[str]:
        """Which of these items the user has saved."""
        ...

    async def delete(self, user_id: str, item_id: str) -> None:
        ...


class FeedbackRepository(Protocol):
    """Per-user thumbs up / down. Every read and write filters ``user_id``."""

    async def set(
        self, user_id: str, item_id: str, value: int, updated_at: datetime
    ) -> ItemFeedback:
        """Store the vote, replacing any earlier one."""
        ...

    async def values_for(self, user_id: str, item_ids: Sequence[str]) -> dict[str, int]:
        """Votes for these items. Items without a vote are left out."""
        ...

    async def delete(self, user_id: str, item_id: str) -> None:
        ...


class RefreshTokenRepository(Protocol):
    """Opaque refresh tokens: store hash of the cookie value only."""

    async def create(self, token: RefreshToken) -> RefreshToken:
        ...

    async def get_by_token_hash(self, token_hash: str) -> RefreshToken | None:
        ...

    async def consume(self, token_hash: str, now: datetime) -> RefreshToken | None:
        """Atomically revoke an unexpired, unrevoked token. None if it cannot be used."""
        ...

    async def revoke(self, token_id: str) -> None:
        ...

    async def revoke_all_for_user(self, user_id: str) -> None:
        ...


class TokenService(Protocol):
    """Issue and verify short-lived access JWTs."""

    def issue_access_token(self, user_id: str, role: str) -> str:
        ...

    def verify_access_token(self, token: str) -> AccessClaims | None:
        ...


class PasswordHasher(Protocol):
    def hash(self, password: str) -> str:
        ...

    def verify(self, stored_hash: str, password: str) -> bool:
        ...


class RefreshTokenCodec(Protocol):
    def new_token(self) -> str:
        ...

    def hash_token(self, raw_token: str) -> str:
        ...
