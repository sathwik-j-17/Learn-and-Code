from functools import lru_cache
from typing import Literal

from pydantic import model_validator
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
    # Render injects RENDER=true; treat that as production even if APP_ENV is unset.
    render: bool = False

    # LLM (used only on demand: summary on first open, chat). See docs/adr/0002.
    use_mock_llm: bool = True
    # Primary provider: mock | hf_router | groq | openai_compatible
    llm_provider: Literal["mock", "hf_router", "groq", "openai_compatible"] = "mock"
    # Tried when the primary fails. Providers without a key are skipped.
    llm_fallback_provider: Literal["", "none", "hf_router", "groq", "openai_compatible"] = "groq"
    llm_timeout_seconds: float = 60.0
    # Output cap per summary. Hosted free tiers count it against tokens-per-minute.
    llm_summary_max_tokens: int = 1000
    # Retries on 429/503 from a provider, honouring its Retry-After hint.
    llm_max_retries: int = 2
    llm_retry_max_wait_seconds: float = 15.0
    # Chat answer + 2-3 follow-up questions; Groq counts this against tokens-per-minute.
    llm_chat_max_tokens: int = 700

    # Hard cap on LLM tokens per UTC day across every provider (0 = no cap). Groq's free
    # tier allows ~200K tokens/day per model; the cap keeps the app inside free limits.
    llm_daily_token_cap: int = 300_000
    # Extra Groq models tried after the primary/fallback, same GROQ_API_KEY, each with its
    # own free daily quota (comma-separated), e.g. "openai/gpt-oss-120b".
    groq_fallback_models: str = ""
    # Optional free fallbacks, enabled only when their key is set.
    gemini_api_key: str = ""
    gemini_base_url: str = "https://generativelanguage.googleapis.com/v1beta/openai"
    gemini_model: str = "gemini-2.5-flash-lite"
    # Meaning-based search (optional): needs GEMINI_API_KEY (free tier). Without it, or with
    # EMBEDDINGS_ENABLED=false, search uses keywords only. Vectors live in their own collection.
    embeddings_enabled: bool = True
    gemini_embedding_model: str = "gemini-embedding-001"
    gemini_embedding_base_url: str = "https://generativelanguage.googleapis.com/v1beta"
    embedding_dimensions: int = 256
    # Items embedded per ingest run (newest first), and a hard cap on texts embedded per UTC day
    # (items plus searches) so the free quota is never exceeded.
    embed_max_per_run: int = 200
    embed_daily_cap: int = 800
    # Cosine similarity a meaning-only result must reach, and how many newest vectors are kept
    # in memory for search.
    semantic_min_similarity: float = 0.6
    semantic_index_size: int = 3000
    openrouter_api_key: str = ""
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    openrouter_model: str = "openai/gpt-oss-20b:free"

    # Prompt Guard 2 on Groq: second opinion only for messages the rules flag as suspicious.
    prompt_guard_enabled: bool = True
    prompt_guard_model: str = "meta-llama/llama-prompt-guard-2-86m"
    # Study chat: how many recent items keyword retrieval looks through, and how many it cites.
    study_chat_pool_size: int = 300
    study_chat_top_k: int = 6

    # Hugging Face Inference Providers router (OpenAI-compatible). Key: HF_TOKEN.
    hf_router_base_url: str = "https://router.huggingface.co/v1"
    hf_model: str = "google/gemma-3-4b-it"
    hf_price_input_per_m: float = 0.05  # USD / 1M tokens, router listing Dec 2026
    hf_price_output_per_m: float = 0.10

    # Groq fallback (OpenAI-compatible).
    groq_api_key: str = ""
    groq_base_url: str = "https://api.groq.com/openai/v1"
    groq_model: str = "openai/gpt-oss-20b"
    groq_price_input_per_m: float = 0.17  # USD / 1M tokens, Groq models page Dec 2026
    groq_price_output_per_m: float = 0.36

    # Any other OpenAI-compatible endpoint (OpenAI, OpenRouter, Ollama, ...).
    llm_api_key: str = ""
    llm_base_url: str = "https://api.groq.com/openai/v1"
    llm_model: str = "openai/gpt-oss-120b"
    llm_price_input_per_m: float = 0.0
    llm_price_output_per_m: float = 0.0

    # Ops: scheduled ingest + protected pipeline trigger.
    scheduler_enabled: bool = False
    ingest_interval_minutes: int = 60
    scheduler_run_on_startup: bool = True
    # Minimum minutes between collections of a slow source, "name=minutes,...". Sources not
    # listed run on every trigger (hourly via GitHub Actions). `?force=true` ignores this.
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
    # Secure cookies require HTTPS. Leave false for local HTTP; true on Render.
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
        return self.app_env == "production" or self.render

    @model_validator(mode="after")
    def _enforce_production_auth(self) -> "Settings":
        if not self.is_production:
            return self
        secret = self.jwt_secret.strip()
        if secret == DEV_JWT_SECRET or len(secret) < 32:
            raise ValueError(
                "JWT_SECRET must be a long random value when APP_ENV=production or RENDER=true"
            )
        if not self.session_cookie_secure:
            raise ValueError(
                "SESSION_COOKIE_SECURE must be true when APP_ENV=production or RENDER=true"
            )
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
