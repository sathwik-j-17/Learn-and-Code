from datetime import datetime

from beanie import Document
from pydantic import Field

from app.domain.enums import ProcessingStatus, SourceType


class RawItemDocument(Document):
    source_name: str
    source_type: SourceType
    title: str
    url: str
    extracted_content: str
    content_hash: str
    processing_status: ProcessingStatus = ProcessingStatus.COLLECTED
    collected_at: datetime
    published_at: datetime | None = None
    external_id: str = ""

    class Settings:
        name = "raw_items"
        indexes = ["content_hash", "url", "source_type"]


class DiscoveryDocument(Document):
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

    class Settings:
        name = "discoveries"
        indexes = ["raw_item_id", "category", "rank_score", "generated_at"]
