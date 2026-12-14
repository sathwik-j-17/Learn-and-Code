"""Tavily web search (optional, free plan = 1,000 credits a month, basic search = 1 credit).

Off unless TAVILY_API_KEY is set. Each call is counted against a monthly cap first (see
app/application/quota.py). The key is sent only in the Authorization header and is never
logged. Results become CollectedItems stored with origin "web", so they are searchable but
never join the home feed.
"""

from datetime import datetime, timezone
from urllib.parse import urlparse

import httpx

from app.adapters.collectors.http import DEFAULT_USER_AGENT
from app.application.quota import Allowance
from app.domain.entities import CollectedItem
from app.domain.enums import SourceType
from app.domain.hashing import content_hash
from app.domain.text import normalize_ws, strip_html

TAVILY_URL = "https://api.tavily.com/search"
MAX_CONTENT_CHARS = 1500


class TavilySearch:
    def __init__(
        self,
        api_key: str,
        allowance: Allowance,
        max_results: int = 5,
        timeout_seconds: float = 10.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._api_key = api_key
        self._allowance = allowance
        self._max_results = max_results
        self._timeout = timeout_seconds
        self._transport = transport

    async def search(self, query: str) -> list[CollectedItem]:
        await self._allowance.take(1)  # raises QuotaExceededError at the cap
        body = {
            "query": query[:400],
            "search_depth": "basic",  # 1 credit; "advanced" costs 2
            "max_results": self._max_results,
            "topic": "general",
            "auto_parameters": False,  # automatic settings can switch to the 2-credit depth
            "include_answer": False,
            "include_raw_content": False,
            "include_images": False,
        }
        async with httpx.AsyncClient(timeout=self._timeout, transport=self._transport) as client:
            response = await client.post(
                TAVILY_URL,
                json=body,
                headers={
                    "Authorization": f"Bearer {self._api_key}",
                    "User-Agent": DEFAULT_USER_AGENT,
                },
            )
        response.raise_for_status()
        return parse_tavily(response.json(), self._max_results)


def parse_tavily(payload: dict, limit: int) -> list[CollectedItem]:
    items: list[CollectedItem] = []
    for result in (payload or {}).get("results") or []:
        url = str(result.get("url") or "").strip()
        title = normalize_ws(strip_html(str(result.get("title") or "")))
        if not url.startswith(("http://", "https://")) or not title:
            continue
        content = normalize_ws(strip_html(str(result.get("content") or "")))[:MAX_CONTENT_CHARS]
        host = (urlparse(url).hostname or "").removeprefix("www.")
        items.append(
            CollectedItem(
                source_name=f"Web ({host})" if host else "Web search",
                source_type=SourceType.WEB_SEARCH,
                title=title,
                url=url,
                extracted_content=content or f"Web result from {host}.",
                published_at=_published(result.get("published_date")),
                content_hash=content_hash(url, title, content),
                external_id=url,
            )
        )
        if len(items) >= limit:
            break
    return items


def _published(value: object) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
