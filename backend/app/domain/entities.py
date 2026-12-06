from dataclasses import dataclass, field
from datetime import datetime, timezone
from uuid import uuid4

from app.domain.enums import Category, ProcessingStatus, SourceType


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


@dataclass(frozen=True)
class CollectedItem:
    """Normalized item produced by a collector before persistence."""

    source_name: str
    source_type: SourceType
    title: str
    url: str
    extracted_content: str
    published_at: datetime | None = None
    content_hash: str = ""
    external_id: str = ""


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


@dataclass
class DiscoveryDraft:
    """Discovery ready to persist, linked to a raw item."""

    raw_item_id: str
    explanation: ExplanationResult
    source_links: list[str] = field(default_factory=list)
    rank_score: float = 0.0
    generated_at: datetime = field(default_factory=utc_now)
    id: str = field(default_factory=lambda: str(uuid4()))


@dataclass
class RankedDiscovery:
    """Discovery as returned to the feed."""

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
