import logging

from app.adapters.llm.prompts import build_deep_dive_prompt
from app.application.dto import (
    ItemNotFoundError,
    SummaryBusyError,
    SummaryGenerationError,
    SummaryNotReadyError,
    SummaryOutcome,
)
from app.application.grounding import ensure_article_text
from app.application.list_feed import is_cache_valid
from app.application.locks import KeyedLocks
from app.domain.card import known_facts
from app.domain.entities import ChatMessage, DiscoveryDraft, RankedDiscovery
from app.domain.enums import ProcessingStatus, kind_for
from app.domain.errors import LlmBudgetExceededError, find_rate_limit
from app.domain.ports import ArticleFetcher, DiscoveryRepository, LlmClient, RawItemRepository

logger = logging.getLogger(__name__)


class SummarizeItem:
    """Generate the plain-language explanation for one item on first open, then cache it.

    Cache key: raw item id + source content hash + prompt version. A second open (or a
    concurrent one) returns the cached explanation without calling the LLM.
    """

    def __init__(
        self,
        raw_items: RawItemRepository,
        discoveries: DiscoveryRepository,
        llm: LlmClient,
        locks: KeyedLocks,
        prompt_version: str,
        fetcher: ArticleFetcher | None = None,
        min_extract_chars: int = 400,
    ) -> None:
        self._raw_items = raw_items
        self._discoveries = discoveries
        self._llm = llm
        self._locks = locks
        self._prompt_version = prompt_version
        self._fetcher = fetcher
        self._min_extract_chars = min_extract_chars

    async def execute(self, item_id: str) -> SummaryOutcome:
        raw = await self._raw_items.get(item_id)
        if raw is None:
            raise ItemNotFoundError(item_id)

        cached = await self._discoveries.get_by_raw_item(raw.id)
        if is_cache_valid(cached, raw, self._prompt_version):
            return SummaryOutcome(raw=raw, discovery=cached, cached=True)  # type: ignore[arg-type]

        async with self._locks.hold(f"summary:{raw.id}"):
            # Another request may have generated it while we waited for the lock.
            cached = await self._discoveries.get_by_raw_item(raw.id)
            if is_cache_valid(cached, raw, self._prompt_version):
                return SummaryOutcome(raw=raw, discovery=cached, cached=True)  # type: ignore[arg-type]

            raw = await ensure_article_text(
                raw, self._raw_items, self._fetcher, self._min_extract_chars
            )
            try:
                explanation = await self._llm.explain(raw)
            except LlmBudgetExceededError:
                raise  # the app's daily cap, not a problem with this item
            except Exception as exc:  # noqa: BLE001
                limited = find_rate_limit(exc)
                if limited is not None:
                    # Transient: the item is fine, so do not mark it failed.
                    logger.warning("summary_rate_limited item=%s error=%s", raw.id, limited)
                    wait = int(limited.retry_after or 10) + 1
                    raise SummaryBusyError(str(limited), retry_after=min(max(wait, 3), 60)) from exc
                logger.warning("summary_failed item=%s error=%s", raw.id, exc)
                await self._raw_items.update_status(raw.id, ProcessingStatus.FAILED)
                raise SummaryGenerationError(str(exc)) from exc

            # Facts the source's own data proves beat anything the model wrote for that label.
            labels = {k.lower() for k in known_facts(raw)}
            explanation.facts = {
                **{k: v for k, v in explanation.facts.items() if k.lower() not in labels},
                **known_facts(raw),
            }
            explanation.kind = explanation.kind or kind_for(raw.source_type).value
            links = [raw.url]
            for key in ("discussion_url", "pdf_url", "github_repo", "project_page"):
                link = raw.extra.get(key)
                if link and link not in links:
                    links.append(link)
            draft = DiscoveryDraft(
                raw_item_id=raw.id,
                explanation=explanation,
                source_links=links,
                content_hash=raw.content_hash,
            )
            saved = await self._discoveries.save(draft, raw)
            await self._raw_items.update_status(raw.id, ProcessingStatus.EXPLAINED)
            raw.processing_status = ProcessingStatus.EXPLAINED
            return SummaryOutcome(raw=raw, discovery=saved, cached=False)


class DeepDiveItem:
    """Tier 2 of the card: the longer explanation, written only when the reader asks.

    Stored on the cached summary (`deep_dive`), so it is generated at most once per summary.
    """

    def __init__(
        self,
        raw_items: RawItemRepository,
        discoveries: DiscoveryRepository,
        llm: LlmClient,
        locks: KeyedLocks,
        prompt_version: str,
        fetcher: ArticleFetcher | None = None,
        min_extract_chars: int = 400,
    ) -> None:
        self._raw_items = raw_items
        self._discoveries = discoveries
        self._llm = llm
        self._locks = locks
        self._prompt_version = prompt_version
        self._fetcher = fetcher
        self._min_extract_chars = min_extract_chars

    async def cached(self, item_id: str) -> RankedDiscovery | None:
        """The summary if it already has a deep dive (a free read), else None."""
        raw = await self._raw_items.get(item_id)
        if raw is None:
            raise ItemNotFoundError(item_id)
        found = await self._discoveries.get_by_raw_item(raw.id)
        if is_cache_valid(found, raw, self._prompt_version) and found and found.deep_dive.strip():
            return found
        return None

    async def execute(self, item_id: str) -> tuple[str, bool]:
        """Returns (deep dive text, cached). The item must already have a summary."""
        raw = await self._raw_items.get(item_id)
        if raw is None:
            raise ItemNotFoundError(item_id)
        async with self._locks.hold(f"deep-dive:{raw.id}"):
            summary = await self._discoveries.get_by_raw_item(raw.id)
            if not is_cache_valid(summary, raw, self._prompt_version) or summary is None:
                raise SummaryNotReadyError(item_id)
            if summary.deep_dive.strip():
                return summary.deep_dive, True
            raw = await ensure_article_text(
                raw, self._raw_items, self._fetcher, self._min_extract_chars
            )
            prompt = build_deep_dive_prompt(
                raw.title, raw.source_name, raw.best_text, kind_for(raw.source_type)
            )
            try:
                reply = await self._llm.chat(
                    prompt.system, [ChatMessage(role="user", content=prompt.user)]
                )
            except LlmBudgetExceededError:
                raise
            except Exception as exc:  # noqa: BLE001
                limited = find_rate_limit(exc)
                if limited is not None:
                    wait = int(limited.retry_after or 10) + 1
                    raise SummaryBusyError(str(limited), retry_after=min(max(wait, 3), 60)) from exc
                logger.warning("deep_dive_failed item=%s error=%s", raw.id, exc)
                raise SummaryGenerationError(str(exc)) from exc
            text = reply.content.strip()
            if not text:
                raise SummaryGenerationError("empty deep dive")
            await self._discoveries.set_deep_dive(summary.id, text)
            return text, False
