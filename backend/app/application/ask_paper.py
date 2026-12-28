"""Ask this paper: resolve a pasted arXiv id, store it if new, summarise it, open its thread."""

import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from app.application.chat_threads import ChatThreads
from app.application.dto import SummaryBusyError, SummaryGenerationError, SummaryOutcome
from app.application.ingest import store_item
from app.application.locks import KeyedLocks
from app.application.related import parse_arxiv_query
from app.application.summarize import SummarizeItem
from app.domain.chat import ChatThread, ChatThreadMode
from app.domain.entities import CollectedItem, RawItemRecord
from app.domain.enums import ItemKind, kind_for
from app.domain.errors import LlmBudgetExceededError
from app.domain.ports import RawItemRepository

logger = logging.getLogger(__name__)

PaperFetcher = Callable[[str], Awaitable[CollectedItem | None]]


class InvalidPaperQueryError(ValueError):
    """The text is not an arXiv id or arxiv.org URL."""


class PaperNotFoundError(LookupError):
    """arXiv has no paper with this id."""


class PaperFetchError(RuntimeError):
    """arXiv could not be reached or returned something unreadable."""


class PaperSummaryError(RuntimeError):
    """The paper is stored but its summary could not be made."""

    def __init__(self, item_id: str, cause: Exception) -> None:
        super().__init__(str(cause))
        self.item_id = item_id
        self.cause = cause


@dataclass
class AskPaperResult:
    summary: SummaryOutcome
    thread: ChatThread
    created: bool


class AskPaper:
    def __init__(
        self,
        raw_items: RawItemRepository,
        fetch: PaperFetcher | None,
        summarize: SummarizeItem,
        threads: ChatThreads,
        locks: KeyedLocks,
        on_created: Callable[[], None] | None = None,
    ) -> None:
        self._raw_items = raw_items
        self._fetch = fetch
        self._summarize = summarize
        self._threads = threads
        self._locks = locks
        self._on_created = on_created

    async def execute(self, user_id: str, query: str) -> AskPaperResult:
        arxiv_id = parse_arxiv_query(query)
        if arxiv_id is None:
            raise InvalidPaperQueryError(query)
        async with self._locks.hold(f"arxiv:{arxiv_id}"):
            raw, created = await self._resolve(arxiv_id)
        if created and self._on_created is not None:
            self._on_created()
        # URL dedupe can return a discussion that linked the same abs page.
        is_paper = kind_for(raw.source_type) == ItemKind.PAPER
        mode = ChatThreadMode.PAPER if is_paper else ChatThreadMode.POST
        thread = await self._threads.create_thread(user_id, mode.value, raw.id)
        try:
            outcome = await self._summarize.execute(raw.id)
        except (LlmBudgetExceededError, SummaryBusyError, SummaryGenerationError) as exc:
            raise PaperSummaryError(raw.id, exc) from exc
        return AskPaperResult(summary=outcome, thread=thread, created=created)

    async def _resolve(self, arxiv_id: str) -> tuple[RawItemRecord, bool]:
        existing = await self._raw_items.find_by_arxiv_id(arxiv_id)
        if existing is not None:
            if existing.origin == "web":
                await self._raw_items.set_origin(existing.id, "collected")
                existing.origin = "collected"
            return existing, False
        if self._fetch is None:
            raise PaperFetchError("arXiv lookup is not configured")
        try:
            item = await self._fetch(arxiv_id)
        except Exception as exc:  # noqa: BLE001
            logger.warning("arxiv_lookup_failed id=%s error=%s", arxiv_id, type(exc).__name__)
            raise PaperFetchError(str(exc)) from exc
        if item is None:
            raise PaperNotFoundError(arxiv_id)
        return await store_item(self._raw_items, item, origin="collected")
