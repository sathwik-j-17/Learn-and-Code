import asyncio
import logging
import time
from dataclasses import dataclass, field
from uuid import uuid4

from app.adapters.auth import Argon2PasswordHasher, JwtTokenService, Sha256RefreshTokenCodec
from app.adapters.collectors import HttpxFetcher, build_collectors
from app.adapters.collectors.arxiv import ARXIV_GATE, fetch_arxiv_by_id
from app.adapters.collectors.http import HttpFetcher, RateGate
from app.adapters.embeddings import GeminiEmbedder
from app.adapters.fetch import HttpArticleFetcher
from app.adapters.llm import UsageTracker, build_llm_client
from app.adapters.llm.factory import GatewayClient
from app.adapters.llm.prompt_guard import GatewayPromptGuard
from app.adapters.llm.prompts import PROMPT_VERSION
from app.adapters.persistence import (
    InMemoryBookmarkRepository,
    InMemoryChatThreadRepository,
    InMemoryChatTurnRepository,
    InMemoryFeedbackRepository,
    InMemoryIngestRunRepository,
    InMemoryRefreshTokenRepository,
    InMemoryUserRepository,
    MongoBookmarkRepository,
    MongoChatThreadRepository,
    MongoChatTurnRepository,
    MongoDiscoveryRepository,
    MongoEmbeddingStore,
    MongoFeedbackRepository,
    MongoIngestRunRepository,
    MongoRawItemRepository,
    MongoRefreshTokenRepository,
    MongoTokenLedger,
    MongoUserRepository,
)
from app.adapters.ranking import CompositeRanker
from app.adapters.ratelimit import SlidingWindowRateLimiter
from app.adapters.related import SemanticScholarClient
from app.adapters.search import build_live_sources
from app.adapters.search.live import LiveSource
from app.adapters.search.tavily import TavilySearch
from app.application.ask_concept import AskConcept, ConceptChat
from app.application.ask_paper import AskPaper
from app.application.auth import AuthService
from app.application.bookmarks import Bookmarks
from app.application.chat import ChatWithItem, StudyChat
from app.application.chat_threads import ChatThreads
from app.application.dto import PipelineRunResult
from app.application.embeddings import EmbedPending, SemanticSearch, VectorIndex
from app.application.feedback import Feedback
from app.application.ingest import RunIngest
from app.application.item_state import ItemState
from app.application.list_feed import GetDiscovery, GetItem, ListFeed
from app.application.locks import KeyedLocks
from app.application.quota import Allowance, UsageLedger
from app.application.related import RelatedPapers
from app.application.schedule import due_sources, parse_intervals
from app.application.search import LiveSearch, LocalSearch
from app.application.summarize import DeepDiveItem, SummarizeItem
from app.core.settings import Settings, get_settings
from app.domain.entities import CollectedItem, IngestRunRecord, utc_now
from app.domain.ports import (
    ArticleFetcher,
    BookmarkRepository,
    ChatThreadRepository,
    ChatTurnRepository,
    Collector,
    DiscoveryRepository,
    Embedder,
    EmbeddingStore,
    FeedbackRepository,
    IngestRunRepository,
    LlmClient,
    PasswordHasher,
    PromptGuard,
    Ranker,
    RawItemRepository,
    RefreshTokenCodec,
    RefreshTokenRepository,
    TokenService,
    UserRepository,
)
from app.domain.query import ParsedQuery

logger = logging.getLogger(__name__)


class IngestAlreadyRunningError(RuntimeError):
    """A pipeline run (manual or scheduled) is already in progress."""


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
    # The collectors' HTTP client, reused for single arXiv lookups.
    http: HttpFetcher | None = None
    arxiv_gate: RateGate = field(default_factory=lambda: ARXIV_GATE)
    ingest_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    ingest_runs: IngestRunRepository = field(default_factory=InMemoryIngestRunRepository)
    prompt_guard: PromptGuard | None = None
    # Meaning-based search: all three are set together, or none (keyword search only).
    embedder: Embedder | None = None
    embedding_store: EmbeddingStore | None = None
    vector_index: VectorIndex | None = None
    users: UserRepository = field(default_factory=InMemoryUserRepository)
    refresh_tokens: RefreshTokenRepository = field(default_factory=InMemoryRefreshTokenRepository)
    chat_thread_store: ChatThreadRepository = field(default_factory=InMemoryChatThreadRepository)
    chat_turn_store: ChatTurnRepository = field(default_factory=InMemoryChatTurnRepository)
    bookmark_store: BookmarkRepository = field(default_factory=InMemoryBookmarkRepository)
    feedback_store: FeedbackRepository = field(default_factory=InMemoryFeedbackRepository)
    chat_jobs: set[asyncio.Task] = field(default_factory=set, repr=False)
    chat_busy: set[str] = field(default_factory=set, repr=False)
    token_service: TokenService | None = None
    password_hasher: PasswordHasher | None = None
    refresh_codec: RefreshTokenCodec | None = None
    auth_limiter: SlidingWindowRateLimiter | None = None
    auth_refresh_limiter: SlidingWindowRateLimiter | None = None
    _auth: AuthService | None = field(default=None, init=False, repr=False)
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
        if self.auth_limiter is None:
            self.auth_limiter = SlidingWindowRateLimiter(
                [(self.settings.auth_rate_limit_per_minute, 60)]
            )
        if self.auth_refresh_limiter is None:
            self.auth_refresh_limiter = SlidingWindowRateLimiter(
                [(self.settings.auth_refresh_rate_limit_per_minute, 60)]
            )
        if self.token_service is None:
            self.token_service = JwtTokenService(
                self.settings.jwt_secret,
                self.settings.jwt_access_ttl_minutes,
            )
        if self.password_hasher is None:
            self.password_hasher = Argon2PasswordHasher()
        if self.refresh_codec is None:
            self.refresh_codec = Sha256RefreshTokenCodec()

    def auth(self) -> AuthService:
        if self._auth is None:
            assert self.token_service is not None
            assert self.password_hasher is not None
            assert self.refresh_codec is not None
            self._auth = AuthService(
                users=self.users,
                refresh_tokens=self.refresh_tokens,
                tokens=self.token_service,
                passwords=self.password_hasher,
                refresh_codec=self.refresh_codec,
                refresh_ttl_days=self.settings.refresh_ttl_days,
                password_min_length=self.settings.auth_password_min_length,
                refresh_reuse_grace_seconds=self.settings.refresh_reuse_grace_seconds,
            )
        return self._auth

    def run_ingest(self) -> RunIngest:
        return RunIngest(collectors=self.collectors, raw_items=self.raw_items)

    async def run_ingest_exclusive(
        self, trigger: str, force: bool = False
    ) -> PipelineRunResult:
        """Run ingest unless another run is in progress (scheduler and manual share this).

        Only sources whose interval has elapsed are collected (see application/schedule.py)
        unless `force`. The run is written to the history afterwards; a history failure
        never fails the run.
        """
        if self.ingest_lock.locked():
            raise IngestAlreadyRunningError("An ingest run is already in progress")
        async with self.ingest_lock:
            started_at = utc_now()
            clock = time.perf_counter()
            history: list[IngestRunRecord] = []
            try:
                history = list(await self.ingest_runs.list_recent(60))
            except Exception:  # noqa: BLE001 - no history means "collect everything"
                logger.warning("ingest history unavailable; collecting all sources")
            due = due_sources(
                [c.name for c in self.collectors],
                parse_intervals(self.settings.source_min_interval_minutes),
                history,
                started_at,
                force=force,
            )
            logger.info(
                "ingest_start trigger=%s force=%s due=%d/%d",
                trigger,
                force,
                len(due),
                len(self.collectors),
            )
            result = await self.run_ingest().execute(due=due)
            if self.embedder is not None:
                await self.embed_pending().execute()  # never raises
            result.run_id = str(uuid4())
            await self._record_run(trigger, force, started_at, clock, result)
            return result

    async def _record_run(self, trigger, force, started_at, clock, result) -> None:  # noqa: ANN001
        run = IngestRunRecord(
            id=result.run_id,
            trigger=trigger,
            started_at=started_at,
            finished_at=utc_now(),
            duration_ms=int((time.perf_counter() - clock) * 1000),
            ok=result.ok,
            total_created=result.total_created,
            forced=force,
            sources=[
                {
                    "source_name": s.source_name,
                    "status": s.status,
                    "collected": s.collected,
                    "created": s.created,
                    "duplicates": s.duplicates,
                    "skipped": s.skipped,
                    "failed": s.failed,
                    "duration_ms": s.duration_ms,
                    "errors": [e[:200] for e in s.errors[:3]],
                }
                for s in result.sources
            ],
        )
        try:
            await self.ingest_runs.save(run)
        except Exception:  # noqa: BLE001
            logger.exception("could not save ingest run history")

    def list_feed(self) -> ListFeed:
        return ListFeed(
            raw_items=self.raw_items,
            ranker=self.ranker,
            max_per_source=self.settings.feed_max_per_source,
            feedback=self.feedback_store,
        )

    def get_item(self) -> GetItem:
        return GetItem(
            raw_items=self.raw_items,
            discoveries=self.discoveries,
            ranker=self.ranker,
            prompt_version=PROMPT_VERSION,
        )

    def bookmarks(self) -> Bookmarks:
        return Bookmarks(self.bookmark_store, self.raw_items, self.ranker)

    def feedback(self) -> Feedback:
        return Feedback(self.feedback_store, self.raw_items)

    def item_state(self) -> ItemState:
        return ItemState(self.bookmark_store, self.feedback_store)

    def _task_client(self, task: str) -> LlmClient:
        return self.llm.for_task(task) if isinstance(self.llm, GatewayClient) else self.llm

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
            llm=self._task_client("deep_dive"),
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
        )

    def chat_threads(self) -> ChatThreads:
        return ChatThreads(
            threads=self.chat_thread_store,
            turns=self.chat_turn_store,
            raw_items=self.raw_items,
            chat_with_item=self.chat_with_item(),
            study_chat=self.study_chat(),
            llm=self._task_client("memory"),
            jobs=self.chat_jobs,
            busy=self.chat_busy,
            concept_chat=self.concept_chat(),
        )

    def concept_chat(self) -> ConceptChat:
        return ConceptChat(
            self.local_search(), self._task_client("concept"), guard=self.prompt_guard
        )

    def ask_concept(self) -> AskConcept:
        return AskConcept(self.concept_chat(), self.chat_threads())

    def ask_paper(self) -> AskPaper:
        http = self.http

        async def fetch(arxiv_id: str) -> CollectedItem | None:
            assert http is not None
            return await fetch_arxiv_by_id(http, arxiv_id, self.arxiv_gate)

        return AskPaper(
            raw_items=self.raw_items,
            fetch=fetch if http is not None else None,
            summarize=self.summarize_item(),
            threads=self.chat_threads(),
            locks=self.locks,
            on_created=self._embed_in_background,
        )

    def _embed_in_background(self) -> None:
        if not (self.embedder and self.embedding_store and self.vector_index):
            return
        task = asyncio.create_task(self.embed_pending().execute())
        self.chat_jobs.add(task)
        task.add_done_callback(self.chat_jobs.discard)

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
) -> tuple[Embedder | None, EmbeddingStore | None, VectorIndex | None]:
    """Gemini embeddings when a key is set and not switched off; otherwise keyword search."""
    if not cfg.embeddings_enabled or not cfg.gemini_api_key:
        return None, None, None
    embedder = GeminiEmbedder(
        cfg.gemini_api_key,
        model=cfg.gemini_embedding_model,
        base_url=cfg.gemini_embedding_base_url,
        dimensions=cfg.embedding_dimensions,
        daily_cap=cfg.embed_daily_cap,
    )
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
    if not cfg.ai_guard_model.strip():
        return None
    return GatewayPromptGuard(cfg.ai_gateway_api_key, cfg.ai_gateway_base_url, cfg.ai_guard_model)


def build_container(settings: Settings | None = None) -> AppContainer:
    cfg = settings or get_settings()
    usage = UsageTracker()
    http = HttpxFetcher(
        timeout_seconds=cfg.http_timeout_seconds,
        host_tokens={"huggingface.co": cfg.hf_token, "api.github.com": cfg.github_token},
    )
    raw_items = MongoRawItemRepository()
    embedder, embedding_store, vector_index = build_embeddings(cfg)
    ledger = MongoTokenLedger()
    live_sources, allowances = build_web_sources(cfg, http, ledger)
    return AppContainer(
        allowances=allowances,
        related_papers=build_related_papers(cfg, allowances, ledger),
        http=http,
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
        discoveries=MongoDiscoveryRepository(),
        ingest_runs=MongoIngestRunRepository(),
        users=MongoUserRepository(),
        refresh_tokens=MongoRefreshTokenRepository(),
        chat_thread_store=MongoChatThreadRepository(),
        chat_turn_store=MongoChatTurnRepository(),
        bookmark_store=MongoBookmarkRepository(),
        feedback_store=MongoFeedbackRepository(),
        llm=build_llm_client(cfg, usage, ledger=ledger),
        usage=usage,
        ranker=CompositeRanker(),
        prompt_guard=build_prompt_guard(cfg),
    )
