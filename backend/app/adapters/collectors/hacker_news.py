import logging
import time
from collections.abc import Sequence
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse

from app.adapters.collectors.base import stub_item
from app.adapters.collectors.http import HttpFetcher
from app.domain.entities import CollectedItem
from app.domain.enums import SourceType
from app.domain.hashing import content_hash
from app.domain.text import ai_relevance, normalize_ws, strip_html

logger = logging.getLogger(__name__)

HN_SEARCH = "https://hn.algolia.com/api/v1/search"
AI_RELEVANCE_GATE = 0.4


class HackerNewsCollector:
    """HN stories via the Algolia API (10,000 requests/hour/IP; no key).

    Runs a few AI keyword queries (matched against titles only) restricted to recent
    stories with a minimum score, merges them by story id, and drops anything whose
    title fails the keyword AI-relevance gate.
    """

    name = "hacker_news"

    def __init__(
        self,
        http: HttpFetcher,
        queries: Sequence[str] = ("LLM", "OpenAI", "Anthropic", "AI agents", "machine learning"),
        min_points: int = 20,
        lookback_hours: int = 48,
        limit: int = 15,
    ) -> None:
        self._http = http
        self._queries = [q.strip() for q in queries if q.strip()]
        self._min_points = min_points
        self._lookback_hours = lookback_hours
        self._limit = limit
        self.partial_errors: list[str] = []

    async def collect(self) -> Sequence[CollectedItem]:
        since = int(time.time()) - self._lookback_hours * 3600
        hits: dict[str, dict[str, Any]] = {}
        errors: list[str] = []
        for query in self._queries:
            try:
                payload = await self._http.get_json(
                    HN_SEARCH,
                    {
                        "query": query,
                        "tags": "story",
                        "restrictSearchableAttributes": "title",
                        "hitsPerPage": self._limit,
                        "numericFilters": f"points>={self._min_points},created_at_i>{since}",
                    },
                )
            except Exception as exc:  # noqa: BLE001 - one query failing is fine
                logger.warning("HN query %r failed: %s", query, exc)
                errors.append(f"{query}: {exc}")
                continue
            for hit in payload.get("hits", []):
                hits.setdefault(str(hit.get("objectID")), hit)
        if errors and len(errors) == len(self._queries):
            raise RuntimeError("All Hacker News queries failed: " + "; ".join(errors))
        self.partial_errors = errors
        return self.parse({"hits": list(hits.values())})

    def parse(self, payload: dict[str, Any]) -> list[CollectedItem]:
        items: list[CollectedItem] = []
        hits = sorted(payload.get("hits", []), key=lambda h: h.get("points") or 0, reverse=True)
        for hit in hits:
            object_id = str(hit.get("objectID") or "")
            title = normalize_ws(hit.get("title") or "")
            if not object_id or not title:
                continue
            story_text = strip_html(hit.get("story_text") or "")
            # Gate on the title only: long Ask HN bodies mention "AI" in passing.
            if ai_relevance(title) < AI_RELEVANCE_GATE:
                continue
            discussion = f"https://news.ycombinator.com/item?id={object_id}"
            url = hit.get("url") or discussion
            domain = urlparse(url).hostname or "news.ycombinator.com"
            content = story_text or f"Link to {domain}, discussed on Hacker News."
            created = hit.get("created_at_i")
            published = (
                datetime.fromtimestamp(int(created), tz=timezone.utc) if created else None
            )
            items.append(
                CollectedItem(
                    source_name="Hacker News",
                    source_type=SourceType.HACKER_NEWS,
                    title=title,
                    url=url,
                    extracted_content=content,
                    published_at=published,
                    content_hash=content_hash(url, title, content),
                    external_id=object_id,
                    metrics={
                        "points": float(hit.get("points") or 0),
                        "comments": float(hit.get("num_comments") or 0),
                    },
                    extra={"discussion_url": discussion, "author": str(hit.get("author") or "")},
                )
            )
            if len(items) >= self._limit:
                break
        return items


class HackerNewsStubCollector:
    name = "hacker_news"

    async def collect(self) -> Sequence[CollectedItem]:
        return [
            stub_item(
                source_name="Hacker News",
                source_type=SourceType.HACKER_NEWS,
                title="Show HN: MCP server for local vector search over your notes",
                url="https://news.ycombinator.com/item?id=stub-mcp-notes",
                extracted_content=(
                    "A Show HN post presents an MCP server that indexes local Markdown notes into "
                    "a vector store and exposes search tools to LLM clients. Commenters discuss "
                    "privacy of local embeddings, chunking strategies, and comparisons with "
                    "existing RAG plugins. The author links a GitHub repo and a short demo."
                ),
                hours_ago=8,
                external_id="stub-mcp-notes",
            )
        ]
