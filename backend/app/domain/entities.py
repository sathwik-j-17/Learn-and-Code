from dataclasses import dataclass, field
from datetime import datetime, timezone
from uuid import uuid4

from app.domain.enums import Category, ProcessingStatus, SourceType, SummaryStatus


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


@dataclass(frozen=True)
class CollectedItem:
    """Normalized item produced by a collector before persistence.

    ``extracted_content`` is the cheap, extractive text the source gave us (abstract,
    RSS description, repo description...). No LLM output is ever stored here.
    ``metrics`` carries popularity signals used for ranking, e.g. ``points``,
    ``upvotes``, ``trending_score``, ``stars``, ``likes``, ``downloads``, ``comments``.
    """

    source_name: str
    source_type: SourceType
    title: str
    url: str
    extracted_content: str
    published_at: datetime | None = None
    content_hash: str = ""
    external_id: str = ""
    metrics: dict[str, float] = field(default_factory=dict)
    tags: list[str] = field(default_factory=list)
    extra: dict[str, str] = field(default_factory=dict)


@dataclass
class RawItemRecord:
    """Domain representation of persisted raw source material."""

    id: str
    source_name: str
    source_type: SourceType
    title: str
    url: str
    extracted_content: str
    content_hash: str
    processing_status: ProcessingStatus
    collected_at: datetime
    published_at: datetime | None = None
    external_id: str = ""
    canonical_url: str = ""
    metrics: dict[str, float] = field(default_factory=dict)
    tags: list[str] = field(default_factory=list)
    extra: dict[str, str] = field(default_factory=dict)
    full_text: str = ""
    """Article body fetched lazily (on first summary/chat) when the extract is thin."""
    origin: str = "collected"
    """"collected" (scheduled collection, feeds the home feed) or "web" (stored by a reader's
    web search: searchable, but kept out of the feed and the library chat pool)."""

    @property
    def summary_status(self) -> SummaryStatus:
        return SummaryStatus.from_processing(self.processing_status)

    @property
    def best_text(self) -> str:
        """Longest grounded text we have for this item (body if fetched, else extract)."""
        body = self.full_text.strip()
        extract = self.extracted_content.strip()
        if body and len(body) > len(extract):
            return body
        return extract


@dataclass
class LlmUsage:
    """Token usage and estimated cost of a single LLM call."""

    provider: str
    model: str
    operation: str = ""
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    latency_ms: int = 0


@dataclass
class ExplanationResult:
    """Structured LLM output grounded in source extract."""

    title: str
    summary_30s: str
    problem: str
    how_it_works: str
    why_it_matters: str
    who_should_care: str
    category: Category
    deep_dive: str
    uncertainty_notes: str
    relevance_score: float
    model: str
    prompt_version: str
    usage: LlmUsage | None = None
    # summary/v4 (layered card). The v3 prose fields above stay empty for v4 results.
    kind: str = ""
    key_points: list[str] = field(default_factory=list)
    use_it_if: str = ""
    facts: dict[str, str] = field(default_factory=dict)
    level: str = ""
    tags: list[str] = field(default_factory=list)


@dataclass
class DiscoveryDraft:
    """Discovery (cached explanation) ready to persist, linked to a raw item."""

    raw_item_id: str
    explanation: ExplanationResult
    source_links: list[str] = field(default_factory=list)
    rank_score: float = 0.0
    generated_at: datetime = field(default_factory=utc_now)
    id: str = field(default_factory=lambda: str(uuid4()))
    content_hash: str = ""


@dataclass
class RankedDiscovery:
    """A cached explanation for one raw item."""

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
    rank_score: float
    source_name: str
    source_type: str
    source_url: str
    source_links: list[str]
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
    key_points: list[str] = field(default_factory=list)
    use_it_if: str = ""
    facts: dict[str, str] = field(default_factory=dict)
    level: str = ""
    tags: list[str] = field(default_factory=list)


@dataclass
class FeedItem:
    """A raw item as shown in the feed: no LLM output, cheap rank score."""

    raw: RawItemRecord
    rank_score: float
    snippet: str
    section: str
    kind: str = "news"
    # Tier 0 of the card, from rules only (see app/domain/card.py).
    tldr: str = ""
    read_minutes: int = 1
    card_tags: list[str] = field(default_factory=list)
    # The signed-in reader's own state for this item.
    bookmarked: bool = False
    feedback: int = 0


@dataclass
class ChatMessage:
    role: str  # "user" | "assistant"
    content: str


@dataclass
class ChatReply:
    content: str
    model: str
    usage: LlmUsage | None = None


@dataclass
class IngestRunRecord:
    """One pipeline run, kept so `/health` and `/api/v1/ops/runs` can show history.

    `sources` holds one dict per collector: source_name, status ("ok" | "error" |
    "not_due"), collected, created, duplicates, skipped, failed, duration_ms, errors.
    """

    id: str
    trigger: str  # "api" (manual or external trigger) | "scheduler" (in-app APScheduler)
    started_at: datetime
    finished_at: datetime
    duration_ms: int
    ok: bool
    total_created: int
    forced: bool = False
    sources: list[dict] = field(default_factory=list)
