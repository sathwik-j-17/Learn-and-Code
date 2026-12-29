from functools import lru_cache
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEV_JWT_SECRET = "dev-only-change-me-jwt-secret-not-for-production"


class Settings(BaseSettings):
    """Application configuration loaded from environment / .env files."""

    model_config = SettingsConfigDict(
        env_file=("../.env", ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    mongodb_uri: str = "mongodb://localhost:27017"
    mongodb_db: str = "ai_knowledge_radar"
    # `production` refuses the public JWT default and requires Secure cookies.
    app_env: Literal["dev", "production"] = "dev"

    # Langfuse OpenAI API root, including /openai/v1.
    ai_gateway_base_url: str = ""
    ai_gateway_api_key: str = Field(default="", repr=False)
    ai_chat_model: str = "route:radar-chat"
    ai_summary_model: str = "route:radar-summary"
    ai_deep_dive_model: str = "route:radar-reasoning"
    ai_memory_model: str = "route:radar-memory"
    ai_concept_model: str = "route:radar-concept"
    ai_guard_model: str = ""
    llm_timeout_seconds: float = Field(default=30, gt=0)
    llm_summary_max_tokens: int = Field(default=1000, gt=0)
    llm_chat_max_tokens: int = Field(default=700, gt=0)
    llm_max_retries: int = Field(default=1, ge=0, le=3)
    llm_retry_max_wait_seconds: float = Field(default=5, ge=0)
    llm_daily_token_cap: int = Field(default=300_000, ge=0)
    qdrant_url: str = ""
    qdrant_api_key: str = Field(default="", repr=False)
    qdrant_items_collection: str = "radar_items_v2"
    qdrant_chunks_collection: str = "radar_chunks_v2"
    embedding_provider: Literal["fastembed", "langfuse"] = "fastembed"
    embedding_model: str = "BAAI/bge-base-en-v1.5"
    embedding_dimensions: int = Field(default=768, gt=0, le=8192)
    embedding_version: str = "v2"
    chunk_target_tokens: int = Field(default=512, ge=64, le=1024)
    chunk_overlap_tokens: int = Field(default=64, ge=0)
    retrieval_timeout_seconds: float = Field(default=4, gt=0)
    semantic_min_similarity: float = Field(default=0.35, ge=-1, le=1)
    study_chat_top_k: int = 6

    # Ops: scheduled ingest + protected pipeline trigger.
    scheduler_enabled: bool = False
    ingest_interval_minutes: int = 60
    scheduler_run_on_startup: bool = True
    # Minimum minutes between collections of a slow source, "name=minutes,...". Sources not
    # listed run on every trigger (scheduler or POST /pipeline/run). `?force=true` ignores this.
    source_min_interval_minutes: str = (
        "arxiv=180,hf_daily_papers=180,github_search=180,"
        "hf_trending_models=180,hf_trending_datasets=180,hf_trending_spaces=180"
    )
    # Shared secret for POST /api/v1/pipeline/run and GET /api/v1/ops/usage
    # (header X-Pipeline-Token). Empty = open, for local dev only.
    pipeline_token: str = ""

    # V2 Layer-1 auth: JWT access + rotating refresh in HttpOnly cookies (ADR 0003).
    # Change JWT_SECRET outside local/dev; never commit a production value.
    jwt_secret: str = DEV_JWT_SECRET
    jwt_access_ttl_minutes: int = 30
    refresh_ttl_days: int = 14
    access_cookie_name: str = "radar_access"
    refresh_cookie_name: str = "radar_refresh"
    # Secure cookies require HTTPS. Leave false for local HTTP; true on HTTPS.
    session_cookie_secure: bool = False
    auth_rate_limit_per_minute: int = 10
    auth_refresh_rate_limit_per_minute: int = 30
    # Concurrent tabs can replay a just-rotated token; treat that as a race, not theft.
    refresh_reuse_grace_seconds: int = 30
    # Minimum password length for register (and login length check is not applied).
    auth_password_min_length: int = 10

    # Abuse / spend guards (per client IP, in-process).
    chat_rate_limit_per_minute: int = 5
    chat_rate_limit_per_day: int = 50
    summary_rate_limit_per_minute: int = 20
    # Use the first X-Forwarded-For address as the client key (only behind a trusted proxy).
    trust_proxy_headers: bool = False

    # Browser origins allowed by CORS (comma-separated). Not needed when the SPA is served
    # by this API (same origin); set it only if the frontend is hosted elsewhere.
    cors_origins: str = (
        "http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000,http://127.0.0.1:3000"
    )
    # Directory holding the built frontend (index.html + assets/). Empty = auto-detect
    # <repo>/frontend/dist; if it does not exist the API runs without serving a UI.
    frontend_dist_dir: str = ""

    api_host: str = "0.0.0.0"
    api_port: int = 8000
    log_level: str = "INFO"

    feed_default_limit: int = 20
    # Cap per source in one feed page (0 = no cap) so e.g. arXiv can't fill the list.
    feed_max_per_source: int = 4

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
    # Refuse to fetch article URLs whose host resolves to a private/loopback address.
    # Only disable in sandboxes whose DNS returns private "fake IPs" for public hosts.
    article_fetch_block_private: bool = True


    # Search. Local search is cheap; "Search the web" calls 4 public APIs, so it is limited
    # harder and each query's results are cached in memory.
    search_rate_limit_per_minute: int = 30
    web_search_rate_limit_per_minute: int = 3
    web_search_rate_limit_per_day: int = 30
    web_search_cache_minutes: int = 30
    web_search_per_source: int = 5
    web_search_timeout_seconds: float = 10.0

    # Optional free-tier extras, both off without a key. Tavily's free plan is 1,000 credits a
    # month and a basic search costs 1, so the cap stays under that. Semantic Scholar's free
    # key allows about 1 request a second; the daily cap is our own limit.
    tavily_api_key: str = ""
    tavily_monthly_cap: int = 800
    tavily_max_results: int = 5
    semantic_scholar_api_key: str = ""
    semantic_scholar_daily_cap: int = 500
    related_papers_count: int = 5

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip().rstrip("/") for o in self.cors_origins.split(",") if o.strip()]

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @model_validator(mode="after")
    def validate_index(self) -> "Settings":
        if self.chunk_overlap_tokens >= self.chunk_target_tokens:
            raise ValueError("Chunk overlap must be less than target")
        if self.qdrant_url or self.qdrant_api_key:
            if not self.qdrant_url.startswith("https://") or not self.qdrant_api_key.strip():
                raise ValueError("Qdrant requires an HTTPS URL and API key")
            if self.qdrant_items_collection == self.qdrant_chunks_collection:
                raise ValueError("Use separate item and passage collections")
            if not self.embedding_model.strip() or self.embedding_model.startswith("route:"):
                raise ValueError("Pin a single embedding model")
        return self

    @model_validator(mode="after")
    def _enforce_production_auth(self) -> "Settings":
        if not self.is_production:
            return self
        secret = self.jwt_secret.strip()
        if secret == DEV_JWT_SECRET or len(secret) < 32:
            raise ValueError(
                "JWT_SECRET must be a long random value when APP_ENV=production"
            )
        if not self.session_cookie_secure:
            raise ValueError(
                "SESSION_COOKIE_SECURE must be true when APP_ENV=production"
            )
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
