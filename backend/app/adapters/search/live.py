"""On-demand web search across HF Hub, arXiv, Hacker News and GitHub.

Only called when the reader presses "Search the web". Each source returns at most a few
CollectedItems shaped exactly like the collectors' output, so they are stored with the
same dedup as scheduled collection. Papers with Code is gone (it redirects to HF).
"""

from collections.abc import Awaitable, Callable
from datetime import datetime, timezone
from urllib.parse import urlparse

from app.adapters.collectors.arxiv import ARXIV_API, ARXIV_GATE, ArxivCollector
from app.adapters.collectors.github_search import GITHUB_SEARCH, GitHubSearchCollector
from app.adapters.collectors.hacker_news import HN_SEARCH
from app.adapters.collectors.http import HttpFetcher, RateGate
from app.adapters.collectors.hugging_face import HF_API, HfTrendingCollector
from app.domain.entities import CollectedItem
from app.domain.enums import SourceType
from app.domain.hashing import content_hash
from app.domain.text import normalize_ws, strip_html

LiveSource = Callable[[str], Awaitable[list[CollectedItem]]]
LIVE_SEARCH_SOURCES = ("hf_models", "arxiv", "hacker_news", "github")


def build_live_sources(
    http: HttpFetcher, per_source: int = 5, arxiv_gate: RateGate = ARXIV_GATE
) -> dict[str, LiveSource]:
    async def hf_models(query: str) -> list[CollectedItem]:
        payload = await http.get_json(
            f"{HF_API}/models", {"search": query, "sort": "likes", "limit": per_source}
        )
        return HfTrendingCollector(http, "models", limit=per_source).parse(payload)

    async def arxiv(query: str) -> list[CollectedItem]:
        await arxiv_gate.wait()  # arXiv: one request every 3 s, shared with collection
        xml = await http.get_text(
            ARXIV_API,
            {"search_query": f'all:"{query}"', "sortBy": "relevance", "max_results": per_source},
        )
        return ArxivCollector(http, limit=per_source).parse(xml)

    async def hacker_news(query: str) -> list[CollectedItem]:
        payload = await http.get_json(
            HN_SEARCH, {"query": query, "tags": "story", "hitsPerPage": per_source}
        )
        return parse_hn(payload, per_source)

    async def github(query: str) -> list[CollectedItem]:
        payload = await http.get_json(
            GITHUB_SEARCH,
            {"q": f"{query} in:name,description,topics", "sort": "stars", "per_page": per_source},
        )
        return GitHubSearchCollector(http, limit=per_source).parse(payload)

    return {"hf_models": hf_models, "arxiv": arxiv, "hacker_news": hacker_news, "github": github}


def parse_hn(payload: dict, limit: int) -> list[CollectedItem]:
    """Like the HN collector, but without its AI-keyword gate: the reader chose the topic."""
    items: list[CollectedItem] = []
    for hit in payload.get("hits", [])[:limit]:
        object_id = str(hit.get("objectID") or "")
        title = normalize_ws(hit.get("title") or "")
        if not object_id or not title:
            continue
        discussion = f"https://news.ycombinator.com/item?id={object_id}"
        url = hit.get("url") or discussion
        domain = urlparse(url).hostname or "news.ycombinator.com"
        text = strip_html(hit.get("story_text") or "")
        content = text or f"Link to {domain}, discussed on Hacker News."
        created = hit.get("created_at_i")
        published = datetime.fromtimestamp(int(created), tz=timezone.utc) if created else None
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
                extra={"discussion_url": discussion},
            )
        )
    return items
