from datetime import datetime

from pydantic import BaseModel, Field


class DiscoveryOut(BaseModel):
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


class FeedResponse(BaseModel):
    items: list[DiscoveryOut]
    count: int


class SourceRunOut(BaseModel):
    source_name: str
    collected: int
    created: int
    duplicates: int
    explained: int
    failed: int
    errors: list[str] = Field(default_factory=list)


class PipelineRunResponse(BaseModel):
    ok: bool
    total_explained: int
    sources: list[SourceRunOut]


class HealthResponse(BaseModel):
    status: str
    service: str = "ai-knowledge-radar"
    use_mock_llm: bool
    llm_provider: str
    llm_model: str
