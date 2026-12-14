"""On-demand web search across HF Hub (papers, models, datasets), arXiv, Hacker News, GitHub
and, when a key is configured, Tavily.

Only called when the reader presses "Search the web". Each source gets its own short keyword
query built from the parsed search (see live_keywords), not the whole typed sentence, and uses
the filters that suit it. Results are CollectedItems shaped exactly like the collectors'
output, so they are stored with the same dedup (origin "web", out of the home feed).
"""

from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

from app.adapters.collectors.arxiv import ARXIV_API, ARXIV_GATE, ArxivCollector
from app.adapters.collectors.github_search import GITHUB_SEARCH, GitHubSearchCollector
from app.adapters.collectors.hacker_news import HN_SEARCH
from app.adapters.collectors.http import HttpFetcher, RateGate
from app.adapters.collectors.hugging_face import HF_API, HfDailyPapersCollector, HfTrendingCollector
from app.domain.entities import CollectedItem
from app.domain.enums import SourceType
from app.domain.hashing import content_hash
from app.domain.query import KIND_WORDS, ParsedQuery
from app.domain.text import normalize_ws, strip_html, tokenize

LiveSource = Callable[[ParsedQuery], Awaitable[list[CollectedItem]]]
LIVE_SEARCH_SOURCES = (
    "hf_papers",
    "hf_models",
    "hf_datasets",
    "arxiv",
    "hacker_news",
    "github",
)
MAX_LIVE_TERMS = 5
HN_MIN_POINTS = 20  # live Hacker News results need this many points (the collector does too)
GITHUB_PUSHED_WITHIN_DAYS = 365


def live_keywords(query: ParsedQuery) -> list[str]:
    """The few words worth sending to a source: phrase words first, then the other terms.

    Words that only name a type ("papers", "models", "repo") are dropped when anything else is
    left, because upstream search engines match them literally and they narrow the results.
    """
    words: list[str] = []
    for phrase in query.phrases:
        words.extend(w for w in tokenize(phrase) if w not in words)
    topical = [t for t in query.terms if t not in KIND_WORDS]
    for term in topical or query.terms:
        if term not in words:
            words.append(term)
    return words[:MAX_LIVE_TERMS]


def build_live_sources(
    http: HttpFetcher,
    per_source: int = 5,
    arxiv_gate: RateGate = ARXIV_GATE,
    now: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
) -> dict[str, LiveSource]:
    def text_of(query: ParsedQuery) -> str:
        return " ".join(live_keywords(query))

    async def hf_papers(query: ParsedQuery) -> list[CollectedItem]:
        payload = await http.get_json(
            f"{HF_API}/papers/search", {"q": text_of(query), "limit": per_source}
        )
        return HfDailyPapersCollector(http, limit=per_source).parse(payload)

    async def hf_models(query: ParsedQuery) -> list[CollectedItem]:
        # "latest" -> newest first; otherwise the models people are using right now.
        sort = "createdAt" if query.recent else "trendingScore"
        payload = await http.get_json(
            f"{HF_API}/models", {"search": text_of(query), "sort": sort, "limit": per_source}
        )
        return HfTrendingCollector(http, "models", limit=per_source).parse(payload)

    async def hf_datasets(query: ParsedQuery) -> list[CollectedItem]:
        payload = await http.get_json(
            f"{HF_API}/datasets",
            {"search": text_of(query), "sort": "trendingScore", "limit": per_source},
        )
        return HfTrendingCollector(http, "datasets", limit=per_source).parse(payload)

    async def arxiv(query: ParsedQuery) -> list[CollectedItem]:
        # Every keyword must appear (AND of all: fields), not one quoted sentence.
        clauses = [f"all:{w}" for w in live_keywords(query)]
        clauses += [f'all:"{" ".join(tokenize(p))}"' for p in query.phrases if tokenize(p)]
        if not clauses:
            return []
        await arxiv_gate.wait()  # arXiv: one request every 3 s, shared with collection
        xml = await http.get_text(
            ARXIV_API,
            {
                "search_query": " AND ".join(dict.fromkeys(clauses)),
                "sortBy": "submittedDate" if query.recent else "relevance",
                "sortOrder": "descending",
                "max_results": per_source,
            },
        )
        return ArxivCollector(http, limit=per_source).parse(xml)

    async def hacker_news(query: ParsedQuery) -> list[CollectedItem]:
        endpoint = HN_SEARCH + "_by_date" if query.recent else HN_SEARCH
        payload = await http.get_json(
            endpoint,
            {
                "query": text_of(query),
                "tags": "story",
                "numericFilters": f"points>={HN_MIN_POINTS}",
                "hitsPerPage": per_source,
            },
        )
        return parse_hn(payload, per_source)

    async def github(query: ParsedQuery) -> list[CollectedItem]:
        since = (now() - timedelta(days=GITHUB_PUSHED_WITHIN_DAYS)).strftime("%Y-%m-%d")
        payload = await http.get_json(
            GITHUB_SEARCH,
            {
                "q": f"{text_of(query)} in:name,description,topics pushed:>{since}",
                "sort": "updated" if query.recent else "stars",
                "order": "desc",
                "per_page": per_source,
            },
        )
        return GitHubSearchCollector(http, limit=per_source).parse(payload)

    return {
        "hf_papers": hf_papers,
        "hf_models": hf_models,
        "hf_datasets": hf_datasets,
        "arxiv": arxiv,
        "hacker_news": hacker_news,
        "github": github,
    }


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
