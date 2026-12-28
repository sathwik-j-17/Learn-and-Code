from datetime import datetime

from beanie import Document
from pydantic import Field
from pymongo import TEXT, IndexModel

from app.domain.enums import ProcessingStatus, SourceType


class RawItemDocument(Document):
    source_name: str
    source_type: SourceType
    title: str
    url: str
    canonical_url: str = ""
    extracted_content: str
    content_hash: str
    processing_status: ProcessingStatus = ProcessingStatus.COLLECTED
    collected_at: datetime
    published_at: datetime | None = None
    external_id: str = ""
    metrics: dict[str, float] = Field(default_factory=dict)
    tags: list[str] = Field(default_factory=list)
    extra: dict[str, str] = Field(default_factory=dict)
    full_text: str = ""
    # Documents written before this field existed read as "collected".
    origin: str = "collected"

    class Settings:
        name = "raw_items"
        indexes = [
            "content_hash",
            "url",
            "canonical_url",
            "source_type",
            "extra.arxiv_id",
            "collected_at",
            "published_at",
            # The collection's one text index (plain MongoDB, works on Atlas M0 and does not
            # use one of the free tier's 3 Atlas Search slots). Powers GET /api/v1/search.
            IndexModel(
                [
                    ("title", TEXT),
                    ("extra.keywords", TEXT),
                    ("tags", TEXT),
                    ("extracted_content", TEXT),
                ],
                name="raw_items_text",
                weights={"title": 10, "extra.keywords": 6, "tags": 4, "extracted_content": 1},
                default_language="english",
            ),
        ]


class DiscoveryDocument(Document):
    """Cached on-demand explanation for one raw item."""

    raw_item_id: str
    title: str
    summary_30s: str
    problem: str
    how_it_works: str
    why_it_matters: str
    who_should_care: str
    category: str
    deep_dive: str
    uncertainty_notes: str = ""
    relevance_score: float = 0.0
    rank_score: float = 0.0
    source_name: str
    source_type: str
    source_url: str
    source_links: list[str] = Field(default_factory=list)
    model: str
    prompt_version: str
    generated_at: datetime
    published_at: datetime | None = None
    content_hash: str = ""
    provider: str = ""
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    kind: str = ""
    key_points: list[str] = Field(default_factory=list)
    use_it_if: str = ""
    facts: dict[str, str] = Field(default_factory=dict)
    level: str = ""
    tags: list[str] = Field(default_factory=list)

    class Settings:
        name = "discoveries"
        indexes = ["raw_item_id", "category", "rank_score", "generated_at"]


class EmbeddingDocument(Document):
    """One item's vector for meaning-based search, kept apart from raw_items so reading the
    feed never loads vectors. `tag` is the model and size; a model change starts afresh."""

    item_id: str
    tag: str
    vector: list[float]
    collected_at: datetime

    class Settings:
        name = "item_embeddings"
        indexes = [
            IndexModel([("item_id", 1), ("tag", 1)], unique=True),
            IndexModel([("tag", 1), ("collected_at", -1)]),
        ]


class IngestRunDocument(Document):
    """One pipeline run. Expires after 60 days so the history never grows without bound."""

    trigger: str
    started_at: datetime
    finished_at: datetime
    duration_ms: int = 0
    ok: bool = True
    total_created: int = 0
    forced: bool = False
    sources: list[dict] = Field(default_factory=list)

    class Settings:
        name = "ingest_runs"
        indexes = [IndexModel([("started_at", -1)], expireAfterSeconds=60 * 24 * 3600)]


class LlmDailyUsageDocument(Document):
    """LLM tokens used per UTC day (the hard daily cap survives restarts). Kept 40 days."""

    day: str
    tokens: int = 0
    created_at: datetime

    class Settings:
        name = "llm_daily_usage"
        indexes = [
            IndexModel([("day", 1)], unique=True),
            IndexModel([("created_at", 1)], expireAfterSeconds=40 * 24 * 3600),
        ]


class UserDocument(Document):
    """Account for V2 Layer-1 auth. Password is Argon2id hash only."""

    email: str
    password_hash: str
    display_name: str
    role: str = "user"
    disabled: bool = False
    prefs: dict = Field(default_factory=dict)
    created_at: datetime
    updated_at: datetime

    class Settings:
        name = "users"
        indexes = [IndexModel([("email", 1)], unique=True)]


class ChatThreadDocument(Document):
    """One conversation owned by a user. ``item_id`` is set for post and paper threads.

    ``summary`` is a rebuildable cache for the model. The turns themselves stay word for word.
    """

    user_id: str
    mode: str
    item_id: str = ""
    item_title: str = ""
    concept: str = ""
    title: str = ""
    pinned: bool = False
    last_seq: int = 0
    summary: str = ""
    summary_through_seq: int = 0
    created_at: datetime
    updated_at: datetime
    message_count: int = 0

    class Settings:
        name = "chat_threads"
        indexes = [
            IndexModel([("user_id", 1), ("pinned", -1), ("updated_at", -1)]),
            IndexModel(
                [("user_id", 1), ("mode", 1), ("item_id", 1)],
                unique=True,
                partialFilterExpression={
                    "mode": {"$in": ["post", "paper"]},
                    "item_id": {"$gt": ""},
                },
            ),
        ]


class ChatTurnDocument(Document):
    """One stored question and answer. Article text, retrieved chunks and prompts stay out."""

    thread_id: str
    user_id: str
    seq: int
    client_id: str
    question: str
    answer: str
    sources: list[dict] = Field(default_factory=list)
    follow_ups: list[str] = Field(default_factory=list)
    scope: str = "in"
    model: str = ""
    input_tokens: int = 0
    output_tokens: int = 0
    created_at: datetime

    class Settings:
        name = "chat_turns"
        indexes = [
            IndexModel([("thread_id", 1), ("seq", 1)], unique=True),
            IndexModel([("thread_id", 1), ("client_id", 1)], unique=True),
            IndexModel([("user_id", 1), ("thread_id", 1), ("seq", 1)]),
            IndexModel(
                [("user_id", 1), ("question", TEXT), ("answer", TEXT)],
                name="chat_turns_text",
                default_language="english",
            ),
        ]


class BookmarkDocument(Document):
    """One item a user saved for later."""

    user_id: str
    item_id: str
    created_at: datetime

    class Settings:
        name = "bookmarks"
        indexes = [
            IndexModel([("user_id", 1), ("item_id", 1)], unique=True),
            IndexModel([("user_id", 1), ("created_at", -1)]),
        ]


class ItemFeedbackDocument(Document):
    """A user's private thumbs up (1) or down (-1). Clearing deletes the document."""

    user_id: str
    item_id: str
    value: int
    updated_at: datetime

    class Settings:
        name = "item_feedback"
        # The compound index also serves lookups by user_id alone.
        indexes = [IndexModel([("user_id", 1), ("item_id", 1)], unique=True)]


class RefreshTokenDocument(Document):
    """Opaque refresh token: cookie value is never stored, only ``token_hash``."""

    user_id: str
    token_hash: str
    expires_at: datetime
    created_at: datetime
    revoked_at: datetime | None = None

    class Settings:
        name = "refresh_tokens"
        indexes = [
            IndexModel([("token_hash", 1)], unique=True),
            IndexModel([("expires_at", 1)], expireAfterSeconds=0),
            "user_id",
        ]
