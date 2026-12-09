from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application configuration loaded from environment / .env files."""

    model_config = SettingsConfigDict(
        env_file=("../.env", ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    mongodb_uri: str = "mongodb://localhost:27017"
    mongodb_db: str = "ai_knowledge_radar"

    use_mock_llm: bool = True
    llm_provider: Literal["mock", "openai_compatible"] = "mock"
    llm_api_key: str = ""
    llm_base_url: str = "https://api.groq.com/openai/v1"
    llm_model: str = "openai/gpt-oss-120b"

    api_host: str = "0.0.0.0"
    api_port: int = 8000
    log_level: str = "INFO"

    feed_default_limit: int = 20

    # Collectors. COLLECTOR_MODE=stub uses offline fixtures (no network).
    collector_mode: Literal["live", "stub"] = "live"
    enabled_sources: str = ""  # comma-separated subset of LIVE_SOURCES; empty = all
    source_item_limit: int = 15
    http_timeout_seconds: float = 15.0
    hf_token: str = ""  # optional: higher Hub API limits; also used for the HF router
    github_token: str = ""  # optional: GitHub search goes from 10 to 30 requests/min
    hn_queries: str = "LLM,OpenAI,Anthropic,AI agents,machine learning"
    hn_min_points: int = 20
    hn_lookback_hours: int = 48
    arxiv_categories: str = "cs.AI,cs.LG,cs.CL"
    github_search_topics: str = "llm,ai-agents,generative-ai"
    github_lookback_days: int = 7
    github_min_stars: int = 20

    # Lazy summaries: fetch the article body on first open when the stored extract
    # is shorter than this many characters (e.g. title-only RSS items).
    article_fetch_min_chars: int = 400


@lru_cache
def get_settings() -> Settings:
    return Settings()
