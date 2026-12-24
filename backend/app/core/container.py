import asyncio
import logging
from dataclasses import dataclass, field

from app.adapters.collectors import HttpxFetcher, build_collectors
from app.adapters.collectors.http import HttpFetcher
from app.adapters.embeddings.factory import build_embedder
from app.adapters.fetch import HttpArticleFetcher
from app.adapters.llm import UsageTracker, build_llm_client
from app.adapters.llm.prompt_guard import GroqPromptGuard
from app.adapters.llm.prompts import PROMPT_VERSION
from app.adapters.persistence import (
    InMemoryIngestRunRepository,
    MongoEmbeddingStore,
)
from app.adapters.ranking import CompositeRanker
from app.adapters.ratelimit import SlidingWindowRateLimiter
from app.adapters.related import SemanticScholarClient
from app.adapters.search import build_live_sources
from app.adapters.search.live import LiveSource
from app.adapters.search.tavily import TavilySearch
from app.application.chat import ChatWithItem, StudyChat
from app.application.dto import PipelineRunResult
from app.application.embeddings import EmbedPending, SemanticSearch, VectorIndex
from app.application.ingest import RunIngest
from app.application.list_feed import GetDiscovery, GetItem, ListFeed
from app.application.locks import KeyedLocks
from app.application.quota import Allowance, UsageLedger
from app.application.related import RelatedPapers
from app.application.search import LiveSearch, LocalSearch
from app.application.summarize import DeepDiveItem, SummarizeItem
from app.core.ingest_runner import run_ingest_exclusive
from app.core.repositories import build_repositories
from app.core.settings import Settings, get_settings
from app.domain.entities import CollectedItem
from app.domain.ports import (
    ArticleFetcher,
    Collector,
    DiscoveryRepository,
    Embedder,
    EmbeddingStore,
    IngestRunRepository,
    LlmClient,
    PromptGuard,
    Ranker,
    RawItemRepository,
)
from app.domain.query import ParsedQuery

logger = logging.getLogger(__name__)


@dataclass
class AppContainer:
    settings: Settings
    collectors: list[Collector]
    raw_items: RawItemRepository
    discoveries: DiscoveryRepository
    llm: LlmClient
    ranker: Ranker
    fetcher: ArticleFetcher | None = None
    locks: KeyedLocks = field(default_factory=KeyedLocks)
    usage: UsageTracker = field(default_factory=UsageTracker)
    chat_limiter: SlidingWindowRateLimiter | None = None
    summary_limiter: SlidingWindowRateLimiter | None = None
    search_limiter: SlidingWindowRateLimiter | None = None
    web_search_limiter: SlidingWindowRateLimiter | None = None
    live_search: LiveSearch | None = None
    # Metered free-tier APIs by name ("tavily"), shown to readers as "used of cap".
    allowances: dict[str, Allowance] = field(default_factory=dict)
    related_papers: RelatedPapers | None = None
    ingest_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    ingest_runs: IngestRunRepository = field(default_factory=InMemoryIngestRunRepository)
    prompt_guard: PromptGuard | None = None
    # Meaning-based search: all three are set together, or none (keyword search only).
    embedder: Embedder | None = None
    embedding_store: EmbeddingStore | None = None
    vector_index: VectorIndex | None = None
    _semantic: SemanticSearch | None = field(default=None, init=False, repr=False)

    def __post_init__(self) -> None:
        if self.chat_limiter is None:
            self.chat_limiter = SlidingWindowRateLimiter(
                [
                    (self.settings.chat_rate_limit_per_minute, 60),
                    (self.settings.chat_rate_limit_per_day, 86_400),
                ]
            )
        if self.search_limiter is None:
            self.search_limiter = SlidingWindowRateLimiter(
                [(self.settings.search_rate_limit_per_minute, 60)]
            )
        if self.web_search_limiter is None:
            self.web_search_limiter = SlidingWindowRateLimiter(
                [
                    (self.settings.web_search_rate_limit_per_minute, 60),
                    (self.settings.web_search_rate_limit_per_day, 86_400),
                ]
            )
        if self.summary_limiter is None:
            self.summary_limiter = SlidingWindowRateLimiter(
                [(self.settings.summary_rate_limit_per_minute, 60)]
            )

    def run_ingest(self) -> RunIngest:
        return RunIngest(collectors=self.collectors, raw_items=self.raw_items)

    async def run_ingest_exclusive(
        self, trigger: str, force: bool = False
    ) -> PipelineRunResult:
        return await run_ingest_exclusive(self, trigger, force)

    def list_feed(self) -> ListFeed:
        return ListFeed(
            raw_items=self.raw_items,
            ranker=self.ranker,
            max_per_source=self.settings.feed_max_per_source,
        )

    def get_item(self) -> GetItem:
        return GetItem(
            raw_items=self.raw_items,
            discoveries=self.discoveries,
            ranker=self.ranker,
            prompt_version=PROMPT_VERSION,
        )

    def summarize_item(self) -> SummarizeItem:
        return SummarizeItem(
            raw_items=self.raw_items,
            discoveries=self.discoveries,
            llm=self.llm,
            locks=self.locks,
            prompt_version=PROMPT_VERSION,
            fetcher=self.fetcher,
            min_extract_chars=self.settings.article_fetch_min_chars,
        )

    def deep_dive_item(self) -> DeepDiveItem:
        return DeepDiveItem(
            raw_items=self.raw_items,
            discoveries=self.discoveries,
            llm=self.llm,
            locks=self.locks,
            prompt_version=PROMPT_VERSION,
            fetcher=self.fetcher,
            min_extract_chars=self.settings.article_fetch_min_chars,
        )

    def chat_with_item(self) -> ChatWithItem:
        return ChatWithItem(
            raw_items=self.raw_items,
            llm=self.llm,
            fetcher=self.fetcher,
            min_extract_chars=self.settings.article_fetch_min_chars,
            guard=self.prompt_guard,
        )

    def study_chat(self) -> StudyChat:
        return StudyChat(
            raw_items=self.raw_items,
            llm=self.llm,
            guard=self.prompt_guard,
            pool_size=self.settings.study_chat_pool_size,
            top_k=self.settings.study_chat_top_k,
            semantic=self.semantic_search(),
        )

    def embed_pending(self) -> EmbedPending:
        assert self.embedder and self.embedding_store and self.vector_index
        return EmbedPending(
            self.embedding_store,
            self.embedder,
            self.vector_index,
            max_per_run=self.settings.embed_max_per_run,
            window=self.settings.semantic_index_size,
        )

    def semantic_search(self) -> SemanticSearch | None:
        if not (self.embedder and self.vector_index):
            return None
        if self._semantic is None:
            self._semantic = SemanticSearch(
                self.embedder,
                self.vector_index,
                min_similarity=self.settings.semantic_min_similarity,
            )
        return self._semantic

    def local_search(self) -> LocalSearch:
        return LocalSearch(raw_items=self.raw_items, semantic=self.semantic_search())

    def get_discovery(self) -> GetDiscovery:
        return GetDiscovery(discoveries=self.discoveries)


def build_embeddings(
    cfg: Settings,
    ledger=None,  # noqa: ANN001
) -> tuple[Embedder | None, EmbeddingStore | None, VectorIndex | None]:
    """Gemini embeddings when a key is set and not switched off; otherwise keyword search."""
    embedder = build_embedder(cfg, ledger)
    if embedder is None:
        return None, None, None
    store = MongoEmbeddingStore()
    return embedder, store, VectorIndex(store, embedder.tag, max_items=cfg.semantic_index_size)


def build_web_sources(
    cfg: Settings, http: HttpFetcher, ledger: UsageLedger
) -> tuple[dict[str, LiveSource], dict[str, Allowance]]:
    """The always-on web sources, plus Tavily when a key is set and its cap is above zero."""
    sources = build_live_sources(http, per_source=cfg.web_search_per_source)
    allowances: dict[str, Allowance] = {}
    if cfg.tavily_api_key and cfg.tavily_monthly_cap > 0:
        allowance = Allowance(ledger, "tavily", cfg.tavily_monthly_cap, "month")
        tavily = TavilySearch(
            cfg.tavily_api_key,
            allowance,
            max_results=cfg.tavily_max_results,
            timeout_seconds=cfg.web_search_timeout_seconds,
        )

        async def tavily_source(query: ParsedQuery) -> list[CollectedItem]:
            return await tavily.search(query.raw)

        sources["tavily"] = tavily_source
        allowances["tavily"] = allowance
    return sources, allowances


def build_related_papers(
    cfg: Settings, allowances: dict[str, Allowance], ledger: UsageLedger
) -> RelatedPapers | None:
    if not cfg.semantic_scholar_api_key or cfg.semantic_scholar_daily_cap <= 0:
        return None
    allowance = Allowance(ledger, "semantic_scholar", cfg.semantic_scholar_daily_cap, "day")
    client = SemanticScholarClient(cfg.semantic_scholar_api_key, allowance)
    return RelatedPapers(client, limit=cfg.related_papers_count)


def build_prompt_guard(cfg: Settings) -> PromptGuard | None:
    """Groq Prompt Guard when a Groq key is set and live LLMs are on; else rules only."""
    if not cfg.prompt_guard_enabled or cfg.use_mock_llm or not cfg.groq_api_key:
        return None
    return GroqPromptGuard(cfg.groq_api_key, cfg.groq_base_url, cfg.prompt_guard_model)


def build_container(settings: Settings | None = None) -> AppContainer:
    cfg = settings or get_settings()
    usage = UsageTracker()
    http = HttpxFetcher(
        timeout_seconds=cfg.http_timeout_seconds,
        host_tokens={"huggingface.co": cfg.hf_token, "api.github.com": cfg.github_token},
    )
    repos = build_repositories(cfg)
    raw_items = repos["raw_items"]
    ledger = repos["ledger"]
    embedder, embedding_store, vector_index = build_embeddings(cfg, ledger)
    live_sources, allowances = build_web_sources(cfg, http, ledger)
    return AppContainer(
        allowances=allowances,
        related_papers=build_related_papers(cfg, allowances, ledger),
        embedder=embedder,
        embedding_store=embedding_store,
        vector_index=vector_index,
        settings=cfg,
        live_search=LiveSearch(
            live_sources,
            raw_items,
            ttl_seconds=cfg.web_search_cache_minutes * 60,
            timeout_seconds=cfg.web_search_timeout_seconds,
        ),
        collectors=build_collectors(cfg, http),
        fetcher=HttpArticleFetcher(
            HttpxFetcher(timeout_seconds=cfg.http_timeout_seconds, max_bytes=3_000_000),
            check_public=cfg.article_fetch_block_private,
        ),
        raw_items=raw_items,
        discoveries=repos["discoveries"],
        ingest_runs=repos["ingest_runs"],
        llm=build_llm_client(cfg, usage, ledger=ledger),
        usage=usage,
        ranker=CompositeRanker(),
        prompt_guard=build_prompt_guard(cfg),
    )
