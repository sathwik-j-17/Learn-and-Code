"""Search: local (Mongo text index) and on-demand live web search."""

import asyncio
import logging
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from app.adapters.qdrant import KnowledgeIndex
from app.adapters.ranking.composite import (
    PRIMARY_METRICS,
    SOURCE_TIER_WEIGHTS,
    CompositeRanker,
)
from app.adapters.search.live import LiveSource
from app.application.embeddings import revision
from app.application.ingest import store_item
from app.domain.entities import RawItemRecord, utc_now
from app.domain.enums import kind_for
from app.domain.errors import QuotaExceededError
from app.domain.ports import RawItemRepository
from app.domain.query import ParsedQuery, parse_query
from app.domain.relevance import Hit, rank_candidates

logger = logging.getLogger(__name__)


def normalize_query(query: str) -> str:
    return " ".join(query.lower().split())[:200]


CANDIDATE_POOL = 200
RRF_K = 60  # reciprocal rank fusion constant


@dataclass
class SearchFilters:
    kinds: frozenset[str] = field(default_factory=frozenset)
    source_types: frozenset[str] = field(default_factory=frozenset)
    since_days: int | None = None
    collected_only: bool = False  # leave out items stored by a reader's web search


@dataclass
class LocalSearchResult:
    query: ParsedQuery
    hits: list[Hit]


class LocalSearch:
    """Combine indexed candidates with lexical matches, validating against Mongo."""

    def __init__(
        self, raw_items: RawItemRepository, semantic: KnowledgeIndex | None = None
    ) -> None:
        self._raw_items = raw_items
        self._semantic = semantic

    async def execute(
        self, query: str, limit: int = 20, filters: SearchFilters | None = None
    ) -> LocalSearchResult:
        parsed = parse_query(query)
        filters = filters or SearchFilters()
        if parsed.is_empty:
            return LocalSearchResult(parsed, [])
        pool: dict[str, RawItemRecord] = {}
        text = parsed.search_text
        records, indexed = await asyncio.gather(
            self._raw_items.search(text, CANDIDATE_POOL, filters=filters),
            self._indexed(parsed.raw, filters, max(50, limit)),
        )
        pool.update((record.id, record) for record in records)
        partial_terms = [t for t in text.split() if len(t) >= 3]
        if not indexed and partial_terms:
            partial = await self._raw_items.search_partial(partial_terms, CANDIDATE_POOL)
            pool.update((record.id, record) for record in partial)

        now = utc_now()
        candidates = [r for r in pool.values() if _passes(r, filters, now)]
        engagement = {
            r.id: CompositeRanker.engagement(r.metrics, PRIMARY_METRICS.get(r.source_type.value))
            for r in candidates
        }
        tier = {r.id: SOURCE_TIER_WEIGHTS.get(r.source_type.value, 0.5) for r in candidates}
        hits = rank_candidates(parsed, candidates, now=now, engagement=engagement, tier=tier)
        if indexed:
            missing = [row["item_id"] for row in indexed if row["item_id"] not in pool]
            if missing:
                pool.update((r.id, r) for r in await self._raw_items.get_many(missing))
            fused = {h.record.id: h for h in hits}
            for rank, hit in enumerate(hits, 1):
                hit.score = 1 / (RRF_K + rank)
            seen = set()
            for rank, row in enumerate(indexed, 1):
                item = pool.get(row["item_id"])
                if (
                    not item
                    or item.id in seen
                    or item.origin != "collected"
                    or revision(item) != row["revision"]
                    or not _passes(item, filters, now)
                ):
                    continue
                seen.add(item.id)
                hit = fused.get(item.id)
                if hit:
                    hit.via = "both"
                else:
                    hit = Hit(record=item, score=0, via="meaning")
                    fused[item.id] = hit
                hit.score += 1 / (RRF_K + rank)
            hits = sorted(fused.values(), key=lambda h: h.score, reverse=True)
        return LocalSearchResult(parsed, hits[:limit])

    async def _indexed(self, query: str, filters: SearchFilters, limit: int) -> list[dict]:
        if not self._semantic:
            return []
        try:
            return await asyncio.wait_for(
                self._semantic.query(
                    query,
                    limit,
                    kinds=filters.kinds,
                    sources=filters.source_types,
                    days=filters.since_days,
                ),
                self._semantic.cfg.retrieval_timeout_seconds,
            )
        except Exception as exc:
            logger.warning("hybrid_search_unavailable error=%s", type(exc).__name__)
            return []


def _passes(record: RawItemRecord, filters: SearchFilters, now: datetime) -> bool:
    if filters.collected_only and record.origin == "web":
        return False
    if filters.kinds and kind_for(record.source_type).value not in filters.kinds:
        return False
    if filters.source_types and record.source_type.value not in filters.source_types:
        return False
    if filters.since_days is not None:
        when = record.published_at or record.collected_at
        if when.tzinfo is None:
            when = when.replace(tzinfo=timezone.utc)
        if now - when > timedelta(days=filters.since_days):
            return False
    return True


@dataclass
class SourceOutcome:
    name: str
    status: str  # "ok" | "error" | "timeout" | "limit" (free-tier allowance used up)
    found: int = 0
    created: int = 0


@dataclass
class LiveSearchResult:
    query: str
    items: list[RawItemRecord] = field(default_factory=list)
    sources: list[SourceOutcome] = field(default_factory=list)
    cached: bool = False


LIVE_KINDS = {
    "hf_papers": "paper",
    "arxiv": "paper",
    "hf_models": "model",
    "hf_datasets": "model",
    "github": "repo",
    "hacker_news": "discussion",
    "tavily": "news",
}


class LiveSearch:
    """Fan out to every live source in parallel (timeout each), store results with the
    collection dedup, cache the result ids per query. Concurrent identical queries share
    one fan-out."""

    def __init__(
        self,
        sources: Mapping[str, LiveSource],
        raw_items: RawItemRepository,
        ttl_seconds: float = 1800,
        timeout_seconds: float = 10,
        clock: Callable[[], float] = time.monotonic,
        max_entries: int = 500,
    ) -> None:
        self._sources = sources
        self._raw_items = raw_items
        self._ttl = ttl_seconds
        self._timeout = timeout_seconds
        self._clock = clock
        self._max_entries = max_entries
        self._cache: dict[
            tuple[str, frozenset[str]], tuple[float, list[str], list[SourceOutcome]]
        ] = {}
        self._inflight: dict[tuple[str, frozenset[str]], asyncio.Task[LiveSearchResult]] = {}

    def is_cached(self, query: str, kinds: frozenset[str] = frozenset()) -> bool:
        hit = self._cache.get((normalize_query(query), kinds))
        return bool(hit and self._clock() - hit[0] < self._ttl)

    async def execute(self, query: str, filters: SearchFilters | None = None) -> LiveSearchResult:
        filters = filters or SearchFilters()
        q = normalize_query(query)
        key = (q, filters.kinds)
        hit = self._cache.get(key)
        if hit and self._clock() - hit[0] < self._ttl:
            batch = {r.id: r for r in await self._raw_items.get_many(hit[1])}
            result = LiveSearchResult(q, [batch[x] for x in hit[1] if x in batch], hit[2], True)
        else:
            task = self._inflight.get(key)
            if task is None:
                task = asyncio.create_task(self._fan_out(q, filters.kinds))
                self._inflight[key] = task
                task.add_done_callback(lambda _: self._inflight.pop(key, None))
            result = await asyncio.shield(task)
        now = utc_now()
        eligible = [r for r in result.items if _passes(r, filters, now)]
        parsed = parse_query(q)
        ranked = rank_candidates(parsed, eligible, now=now)
        order = {h.record.id: i for i, h in enumerate(ranked)}
        eligible.sort(key=lambda r: order.get(r.id, len(order)))
        return LiveSearchResult(q, eligible, result.sources, result.cached)

    async def _fan_out(self, q: str, kinds: frozenset[str]) -> LiveSearchResult:
        names = [n for n in self._sources if not kinds or LIVE_KINDS.get(n) in kinds]
        parsed = parse_query(q)
        if parsed.is_empty:
            return LiveSearchResult(q)
        results = await asyncio.gather(
            *(asyncio.wait_for(self._sources[n](parsed), self._timeout) for n in names),
            return_exceptions=True,
        )
        items: list[RawItemRecord] = []
        outcomes: list[SourceOutcome] = []
        seen: set[str] = set()
        for name, result in zip(names, results, strict=True):
            if isinstance(result, BaseException):
                if isinstance(result, QuotaExceededError):
                    outcomes.append(SourceOutcome(name, "limit"))
                    continue
                status = "timeout" if isinstance(result, TimeoutError) else "error"
                logger.warning("live_search source=%s failed: %s", name, type(result).__name__)
                outcomes.append(SourceOutcome(name, status))
                continue
            outcome = SourceOutcome(name, "ok", found=len(result))
            for collected in result:
                try:
                    record, created = await store_item(self._raw_items, collected, origin="web")
                except Exception:  # noqa: BLE001
                    logger.exception("live_search could not store an item from %s", name)
                    continue
                if record.id in seen:
                    continue
                seen.add(record.id)
                outcome.created += int(created)
                items.append(record)
            outcomes.append(outcome)
        if any(o.status == "ok" for o in outcomes):
            if len(self._cache) >= self._max_entries:
                self._cache.pop(next(iter(self._cache)))
            self._cache[(q, kinds)] = (self._clock(), [i.id for i in items], outcomes)
        return LiveSearchResult(q, items, outcomes)
