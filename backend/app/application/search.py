"""Search: local (Mongo text index) and on-demand live web search."""

import asyncio
import logging
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field

from app.adapters.search.live import LiveSource
from app.application.ingest import store_item
from app.domain.entities import RawItemRecord
from app.domain.ports import RawItemRepository

logger = logging.getLogger(__name__)


def normalize_query(query: str) -> str:
    return " ".join(query.lower().split())[:200]


class LocalSearch:
    def __init__(self, raw_items: RawItemRepository) -> None:
        self._raw_items = raw_items

    async def execute(self, query: str, limit: int = 20) -> list[RawItemRecord]:
        q = normalize_query(query)
        if len(q) < 2:
            return []
        return list(await self._raw_items.search(q, limit))


@dataclass
class SourceOutcome:
    name: str
    status: str  # "ok" | "error" | "timeout"
    found: int = 0
    created: int = 0


@dataclass
class LiveSearchResult:
    query: str
    items: list[RawItemRecord] = field(default_factory=list)
    sources: list[SourceOutcome] = field(default_factory=list)
    cached: bool = False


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
        self._cache: dict[str, tuple[float, list[str], list[SourceOutcome]]] = {}
        self._inflight: dict[str, asyncio.Task[LiveSearchResult]] = {}

    def is_cached(self, query: str) -> bool:
        hit = self._cache.get(normalize_query(query))
        return bool(hit and self._clock() - hit[0] < self._ttl)

    async def execute(self, query: str) -> LiveSearchResult:
        q = normalize_query(query)
        hit = self._cache.get(q)
        if hit and self._clock() - hit[0] < self._ttl:
            found = [await self._raw_items.get(x) for x in hit[1]]
            return LiveSearchResult(q, [i for i in found if i], hit[2], cached=True)
        task = self._inflight.get(q)
        if task is None:
            task = asyncio.ensure_future(self._fan_out(q))
            self._inflight[q] = task
            task.add_done_callback(lambda _: self._inflight.pop(q, None))
        return await asyncio.shield(task)

    async def _fan_out(self, q: str) -> LiveSearchResult:
        names = list(self._sources)
        results = await asyncio.gather(
            *(asyncio.wait_for(self._sources[n](q), self._timeout) for n in names),
            return_exceptions=True,
        )
        items: list[RawItemRecord] = []
        outcomes: list[SourceOutcome] = []
        seen: set[str] = set()
        for name, result in zip(names, results, strict=True):
            if isinstance(result, BaseException):
                status = "timeout" if isinstance(result, TimeoutError) else "error"
                logger.warning("live_search source=%s failed: %s", name, type(result).__name__)
                outcomes.append(SourceOutcome(name, status))
                continue
            outcome = SourceOutcome(name, "ok", found=len(result))
            for collected in result:
                try:
                    record, created = await store_item(self._raw_items, collected)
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
            self._cache[q] = (self._clock(), [i.id for i in items], outcomes)
        return LiveSearchResult(q, items, outcomes)
