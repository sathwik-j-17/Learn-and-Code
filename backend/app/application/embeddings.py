"""Meaning-based search plumbing: embed items after ingest, keep their vectors in memory, and
find the ones nearest a query. Everything here is optional: without an embedder the app
searches by keywords only, and any embedding failure degrades to that.
"""

import asyncio
import logging
import operator
import time
from array import array
from collections import OrderedDict
from collections.abc import Callable

from app.domain.card import tldr_for
from app.domain.entities import RawItemRecord
from app.domain.errors import EmbeddingError
from app.domain.ports import Embedder, EmbeddingStore

logger = logging.getLogger(__name__)

MAX_TEXT_CHARS = 1200


def embedding_text(raw: RawItemRecord) -> str:
    """What represents an item: title, the one-line TL;DR (or the start of the text), tags."""
    body = tldr_for(raw) or raw.extracted_content.strip()
    parts = [raw.title.strip(), body[:700], " ".join(raw.tags[:6])]
    return "\n".join(p for p in parts if p)[:MAX_TEXT_CHARS]


class EmbedPending:
    """After each ingest, embed up to `max_per_run` items that have no vector yet (newest first),
    so the backlog fills in gradually and stays inside the free daily quota."""

    def __init__(
        self,
        store: EmbeddingStore,
        embedder: Embedder,
        index: "VectorIndex",
        *,
        max_per_run: int = 200,
        window: int = 3000,
        batch_size: int = 50,
    ) -> None:
        self._store = store
        self._embedder = embedder
        self._index = index
        self._max = max_per_run
        self._window = window
        self._batch = batch_size

    async def execute(self) -> int:
        """Returns how many items were embedded. Never raises."""
        done = 0
        try:
            pending = list(await self._store.missing(self._embedder.tag, self._window, self._max))
            for start in range(0, len(pending), self._batch):
                chunk = pending[start : start + self._batch]
                vectors = await self._embedder.embed_documents([embedding_text(r) for r in chunk])
                await self._store.save(
                    self._embedder.tag, {r.id: v for r, v in zip(chunk, vectors, strict=True)}
                )
                done += len(chunk)
        except EmbeddingError as exc:
            logger.warning("embed_pending stopped: %s", exc)
        except Exception:  # noqa: BLE001 - embeddings must never fail an ingest run
            logger.exception("embed_pending failed")
        if done:
            self._index.invalidate()
            logger.info("embed_pending embedded=%d", done)
        return done


class VectorIndex:
    """The newest `max_items` vectors held in memory as float32 arrays (about 1 KB per item at
    256 dimensions), reloaded every `ttl_seconds`. Brute-force cosine: fine for thousands of
    items, and it needs no Atlas Search index (the free tier has only 3)."""

    def __init__(
        self,
        store: EmbeddingStore,
        tag: str,
        *,
        max_items: int = 3000,
        ttl_seconds: float = 600,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._store = store
        self._tag = tag
        self._max = max_items
        self._ttl = ttl_seconds
        self._clock = clock
        self._loaded_at: float | None = None
        self._rows: list[tuple[str, array]] = []
        self._lock = asyncio.Lock()

    def invalidate(self) -> None:
        self._loaded_at = None

    async def _rows_now(self) -> list[tuple[str, array]]:
        fresh = self._loaded_at is not None and self._clock() - self._loaded_at < self._ttl
        if not fresh:
            async with self._lock:
                if self._loaded_at is None or self._clock() - self._loaded_at >= self._ttl:
                    loaded = await self._store.load(self._tag, self._max)
                    self._rows = [(i, array("f", v)) for i, v in loaded]
                    self._loaded_at = self._clock()
        return self._rows

    async def nearest(
        self, query: list[float], k: int, min_similarity: float
    ) -> list[tuple[str, float]]:
        rows = await self._rows_now()
        scored = []
        for item_id, vector in rows:
            similarity = sum(map(operator.mul, query, vector))  # unit vectors: dot = cosine
            if similarity >= min_similarity:
                scored.append((item_id, similarity))
        scored.sort(key=lambda pair: pair[1], reverse=True)
        return scored[:k]

    @property
    def size(self) -> int:
        return len(self._rows)


class SemanticSearch:
    """Query text -> the nearest items by meaning. Returns [] on any problem."""

    def __init__(
        self,
        embedder: Embedder,
        index: VectorIndex,
        *,
        min_similarity: float = 0.6,
        timeout_seconds: float = 5.0,
        cache_size: int = 256,
    ) -> None:
        self._embedder = embedder
        self._index = index
        self._min = min_similarity
        self._timeout = timeout_seconds
        self._cache: OrderedDict[str, list[float]] = OrderedDict()
        self._cache_size = cache_size

    async def nearest(self, query: str, k: int = 20) -> list[tuple[str, float]]:
        text = " ".join(query.lower().split())
        if not text:
            return []
        try:
            vector = self._cache.get(text)
            if vector is None:
                vector = await asyncio.wait_for(self._embedder.embed_query(text), self._timeout)
                self._cache[text] = vector
                if len(self._cache) > self._cache_size:
                    self._cache.popitem(last=False)
            else:
                self._cache.move_to_end(text)
            return await self._index.nearest(vector, k, self._min)
        except (EmbeddingError, TimeoutError) as exc:
            logger.warning("semantic_search skipped: %s", exc or type(exc).__name__)
        except Exception:  # noqa: BLE001
            logger.exception("semantic_search failed")
        return []
