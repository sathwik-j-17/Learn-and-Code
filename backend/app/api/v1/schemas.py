from datetime import datetime

from pydantic import BaseModel, Field, StrictInt, field_validator


class FeedItemOut(BaseModel):
    """A raw item card. No LLM output: title, source, extractive snippet, link."""

    id: str
    title: str
    snippet: str
    url: str
    source_name: str
    source_type: str
    section: str
    kind: str = "news"  # paper | model | repo | news | discussion
    published_at: datetime | None = None
    collected_at: datetime
    metrics: dict[str, float] = Field(default_factory=dict)
    tags: list[str] = Field(default_factory=list)
    extra: dict[str, str] = Field(default_factory=dict)
    rank_score: float
    summary_status: str
    # Tier 0 of the card (rules only, no AI): one-line TL;DR, read time, up to 3 tags.
    tldr: str = ""
    read_minutes: int = 1
    card_tags: list[str] = Field(default_factory=list)
    # Local search only: which query words matched, and where (title, tags, text).
    matched: list[str] = Field(default_factory=list)
    matched_in: list[str] = Field(default_factory=list)
    # Local search: "keyword", "meaning" (found by meaning only) or "both".
    match_via: str = ""
    # "collected" (scheduled collection) or "web" (found by a reader's web search; these are
    # searchable but never appear in the home feed).
    origin: str = "collected"
    # Private to the signed-in reader.
    bookmarked: bool = False
    feedback: int = 0  # 1 up, -1 down, 0 none


class FeedResponse(BaseModel):
    items: list[FeedItemOut]
    count: int
    section: str | None = None


class BookmarkCreate(BaseModel):
    item_id: str = Field(min_length=1, max_length=100)


class BookmarkOut(BaseModel):
    id: str
    item_id: str
    created_at: datetime
    item: FeedItemOut


class BookmarkListOut(BaseModel):
    items: list[FeedItemOut]
    count: int


class FeedbackIn(BaseModel):
    value: StrictInt

    @field_validator("value")
    @classmethod
    def _up_or_down(cls, value: int) -> int:
        if value not in (1, -1):
            raise ValueError("value must be 1 or -1")
        return value


class FeedbackOut(BaseModel):
    item_id: str
    value: int
    updated_at: datetime


class SearchSourceOut(BaseModel):
    name: str
    status: str  # "ok" | "error" | "timeout"
    found: int = 0
    created: int = 0


class SearchInterpretationOut(BaseModel):
    """How the query was understood, so the page can say what it searched for."""

    terms: list[str] = Field(default_factory=list)
    phrases: list[str] = Field(default_factory=list)
    ignored: list[str] = Field(default_factory=list)
    recent: bool = False
    popular: bool = False
    is_question: bool = False
    kinds: list[str] = Field(default_factory=list)  # filter given in the request
    since_days: int | None = None


class QuotaOut(BaseModel):
    """A metered free-tier source: "used" of "cap" requests this "period"."""

    name: str
    used: int
    cap: int
    period: str  # "month" | "day"


class QuotaResponse(BaseModel):
    quotas: list[QuotaOut] = Field(default_factory=list)


class RelatedPaperOut(BaseModel):
    title: str
    url: str
    year: int | None = None
    citations: int | None = None
    tldr: str = ""


class RelatedPapersResponse(BaseModel):
    """"off" (no Semantic Scholar key), "none" (not an arXiv paper), "limit", "error" or "ok"."""

    status: str
    papers: list[RelatedPaperOut] = Field(default_factory=list)


class SearchResponse(BaseModel):
    """Local search (GET /api/v1/search) or "Search the web" (POST /api/v1/search/web)."""

    query: str
    items: list[FeedItemOut]
    count: int
    mode: str = "local"  # "local" | "web"
    cached: bool = False
    sources: list[SearchSourceOut] = Field(default_factory=list)
    interpreted: SearchInterpretationOut | None = None  # local mode only


class DiscoveryOut(BaseModel):
    """Cached plain-language explanation of one item (generated on first open)."""

    id: str
    raw_item_id: str
    title: str
    summary_30s: str
    problem: str
    how_it_works: str
    why_it_matters: str
    who_should_care: str
    category: str
    deep_dive: str
    uncertainty_notes: str
    relevance_score: float
    source_name: str
    source_type: str
    source_url: str
    source_links: list[str]
    model: str
    prompt_version: str
    generated_at: datetime
    published_at: datetime | None = None
    provider: str = ""
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    # summary/v4 layered card. summary_30s holds the TL;DR; the v3 prose fields
    # (problem, how_it_works, why_it_matters, who_should_care) are empty for v4.
    kind: str = ""
    key_points: list[str] = Field(default_factory=list)
    use_it_if: str = ""
    facts: dict[str, str] = Field(default_factory=dict)
    level: str = ""
    tags: list[str] = Field(default_factory=list)


class ItemDetailOut(BaseModel):
    item: FeedItemOut
    summary: DiscoveryOut | None = None


class SummarizeResponse(BaseModel):
    item_id: str
    cached: bool
    summary: DiscoveryOut


class AskPaperIn(BaseModel):
    query: str = Field(min_length=1, max_length=300)


class AskPaperOut(BaseModel):
    item: FeedItemOut
    summary: DiscoveryOut
    thread_id: str
    created: bool  # true when this request stored a new raw item
    cached: bool = False  # true when the summary came from the cache


class DeepDiveResponse(BaseModel):
    """The on-request "go deeper" text (tier 2). Cached on the summary once written."""

    item_id: str
    cached: bool
    deep_dive: str


class ChatMessageIn(BaseModel):
    role: str = Field(pattern="^(user|assistant)$")
    content: str = Field(min_length=1, max_length=2000)


class ChatRequest(BaseModel):
    messages: list[ChatMessageIn] = Field(min_length=1, max_length=20)


class StudyChatRequest(ChatRequest):
    """Unified chat: with item_id it is the post chat, without it the library chat."""

    item_id: str | None = Field(default=None, max_length=64)


class ChatSourceOut(BaseModel):
    n: int
    item_id: str
    title: str
    url: str
    source_name: str


class AskConceptIn(BaseModel):
    # Length 2-80 is checked after trimming, by the use case.
    concept: str = Field(max_length=500)


class AskConceptOut(BaseModel):
    concept: str
    definition: str
    sources: list[ChatSourceOut] = Field(default_factory=list)
    related: list[FeedItemOut] = Field(default_factory=list)
    thread_id: str
    scope: str = "in"


class ChatResponse(BaseModel):
    item_id: str | None = None
    reply: ChatMessageIn
    model: str
    context_chunks: int
    # 0-3 post-specific questions the reader may ask next (generated with the answer).
    follow_ups: list[str] = Field(default_factory=list)
    scope: str = "in"  # "in" | "out" (off-topic, redirected) | "unsafe" (declined)
    mode: str = "post"  # "post" | "paper" | "library" | "concept"
    sources: list[ChatSourceOut] = Field(default_factory=list)
    thread_id: str | None = None


class ChatTurnRequest(BaseModel):
    """The product UI sends only the new user question; history lives on the server."""

    content: str = Field(min_length=1, max_length=2000)
    client_id: str | None = Field(default=None, max_length=64)


class ChatThreadCreate(BaseModel):
    mode: str = Field(pattern="^(library|post|paper|concept)$")
    item_id: str | None = Field(default=None, max_length=64)


class ChatThreadPatch(BaseModel):
    title: str | None = Field(default=None, max_length=80)
    pinned: bool | None = None


class ChatThreadOut(BaseModel):
    id: str
    mode: str
    item_id: str | None = None
    item_title: str = ""
    concept: str = ""
    title: str = ""
    pinned: bool = False
    created_at: datetime
    updated_at: datetime
    message_count: int = 0
    last_seq: int = 0


class ChatThreadListOut(BaseModel):
    threads: list[ChatThreadOut] = Field(default_factory=list)
    next_cursor: str | None = None


class ChatTurnOut(BaseModel):
    seq: int
    question: str
    answer: str
    sources: list[ChatSourceOut] = Field(default_factory=list)
    follow_ups: list[str] = Field(default_factory=list)
    scope: str = "in"
    model: str = ""
    created_at: datetime


class ChatThreadDetailOut(ChatThreadOut):
    turns: list[ChatTurnOut] = Field(default_factory=list)
    has_more: bool = False
    next_before: int | None = None


class SourceRunOut(BaseModel):
    source_name: str
    collected: int
    created: int
    duplicates: int
    skipped: int = 0
    failed: int
    duration_ms: int = 0
    errors: list[str] = Field(default_factory=list)
    # "ok" | "error" | "not_due" (skipped because its per-source interval has not elapsed)
    status: str = "ok"


class PipelineRunResponse(BaseModel):
    ok: bool
    total_created: int
    sources: list[SourceRunOut]
    run_id: str = ""
    duration_ms: int = 0


class IngestRunOut(BaseModel):
    id: str
    trigger: str
    started_at: datetime
    finished_at: datetime
    duration_ms: int
    ok: bool
    total_created: int
    forced: bool = False
    sources: list[dict] = Field(default_factory=list)


class RunsResponse(BaseModel):
    runs: list[IngestRunOut]


class LastIngestOut(BaseModel):
    """The most recent pipeline run, so a stale feed is visible at a glance."""

    started_at: datetime
    finished_at: datetime
    trigger: str
    ok: bool
    total_created: int
    minutes_ago: int


class HealthResponse(BaseModel):
    status: str
    service: str = "ai-knowledge-radar"
    use_mock_llm: bool
    llm_provider: str
    llm_model: str
    llm_chain: list[str] = Field(default_factory=list)
    collector_mode: str = ""
    sources: list[str] = Field(default_factory=list)
    scheduler_enabled: bool = False
    next_ingest_at: datetime | None = None
    pipeline_protected: bool = False
    last_ingest: LastIngestOut | None = None


class UsageRow(BaseModel):
    provider: str
    model: str
    operation: str
    calls: int
    failures: int
    input_tokens: int
    output_tokens: int
    cost_usd: float


class UsageResponse(BaseModel):
    """LLM usage since the API process started (resets on restart)."""

    total_calls: int
    total_cost_usd: float
    by_model: list[UsageRow]
