"""Related papers for a paper card, with a per-paper cache so each paper costs one call a day."""

import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field

from app.adapters.related.semantic_scholar import RelatedPaper, SemanticScholarClient
from app.domain.entities import RawItemRecord
from app.domain.enums import ItemKind, kind_for
from app.domain.errors import QuotaExceededError

_ARXIV_URL = re.compile(r"arxiv\.org/(?:abs|pdf)/([0-9]{4}\.[0-9]{4,5})")
_ARXIV_ID = re.compile(r"^[0-9]{4}\.[0-9]{4,5}$")


def arxiv_id_of(record: RawItemRecord) -> str | None:
    """The arXiv id of a paper item (collectors store it in extra), else read it off the URL."""
    if kind_for(record.source_type) != ItemKind.PAPER:
        return None
    stored = (record.extra.get("arxiv_id") or "").strip()
    if _ARXIV_ID.match(stored):
        return stored
    match = _ARXIV_URL.search(record.url) or _ARXIV_URL.search(record.extra.get("pdf_url", ""))
    return match.group(1) if match else None


@dataclass
class RelatedResult:
    status: str  # "ok" | "off" | "none" (not a paper) | "limit" | "error"
    papers: list[RelatedPaper] = field(default_factory=list)


class RelatedPapers:
    def __init__(
        self,
        client: SemanticScholarClient | None,
        limit: int = 5,
        ttl_seconds: float = 86_400,
        clock: Callable[[], float] = time.monotonic,
        max_entries: int = 1000,
    ) -> None:
        self._client = client
        self._limit = limit
        self._ttl = ttl_seconds
        self._clock = clock
        self._max = max_entries
        self._cache: dict[str, tuple[float, list[RelatedPaper]]] = {}

    @property
    def enabled(self) -> bool:
        return self._client is not None

    async def execute(self, record: RawItemRecord) -> RelatedResult:
        if self._client is None:
            return RelatedResult("off")
        arxiv_id = arxiv_id_of(record)
        if arxiv_id is None:
            return RelatedResult("none")
        cached = self._cache.get(arxiv_id)
        if cached and self._clock() - cached[0] < self._ttl:
            return RelatedResult("ok", cached[1])
        try:
            papers = await self._client.related(arxiv_id, self._limit)
        except QuotaExceededError:
            return RelatedResult("limit")
        except Exception:  # noqa: BLE001 - the box is optional; never break the paper card
            return RelatedResult("error")
        if len(self._cache) >= self._max:
            self._cache.pop(next(iter(self._cache)))
        self._cache[arxiv_id] = (self._clock(), papers)
        return RelatedResult("ok", papers)
