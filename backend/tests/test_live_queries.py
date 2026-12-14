"""Each live source gets its own short keyword query, not the typed sentence."""

from datetime import datetime, timezone
from pathlib import Path

import httpx

from app.adapters.collectors.http import HttpxFetcher, RateGate
from app.adapters.search.live import build_live_sources, live_keywords
from app.domain.query import parse_query

FIXTURES = Path(__file__).parent / "fixtures"
NOW = datetime(2026, 12, 14, tzinfo=timezone.utc)


def _sources(seen: list[httpx.URL]):
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url)
        host = request.url.host
        if host == "export.arxiv.org":
            return httpx.Response(200, text=(FIXTURES / "arxiv.xml").read_text())
        if host == "huggingface.co" and request.url.path == "/api/papers/search":
            return httpx.Response(200, text=(FIXTURES / "hf_daily_papers.json").read_text())
        if host == "huggingface.co":
            return httpx.Response(200, text=(FIXTURES / "hf_models.json").read_text())
        if host == "hn.algolia.com":
            return httpx.Response(200, text=(FIXTURES / "hn_algolia.json").read_text())
        return httpx.Response(200, text=(FIXTURES / "github_search.json").read_text())

    http = HttpxFetcher(transport=httpx.MockTransport(handler))
    return build_live_sources(http, per_source=3, arxiv_gate=RateGate(0), now=lambda: NOW)


def test_keywords_drop_filler_and_type_words_but_keep_the_topic():
    parsed = parse_query("what are the latest papers about retrieval augmented generation?")
    assert live_keywords(parsed) == ["retrieval", "augmented", "generation"]
    assert live_keywords(parse_query("github repos")) == ["github", "repos"]  # nothing else left
    assert live_keywords(parse_query('"vector database" benchmarks')) == [
        "vector",
        "database",
        "benchmarks",
    ]
    long = parse_query("one two three four five six seven")
    assert len(live_keywords(long)) == 5


async def test_hugging_face_paper_search_uses_the_keywords():
    seen: list[httpx.URL] = []
    items = await _sources(seen)["hf_papers"](parse_query("papers on speculative decoding"))
    assert seen[0].path == "/api/papers/search"
    assert seen[0].params["q"] == "speculative decoding"
    assert items and items[0].url.startswith("https://huggingface.co/papers/")


async def test_hugging_face_models_sort_by_trend_or_by_newest():
    seen: list[httpx.URL] = []
    sources = _sources(seen)
    await sources["hf_models"](parse_query("llama"))
    await sources["hf_models"](parse_query("latest llama"))
    assert [u.params["sort"] for u in seen] == ["trendingScore", "createdAt"]
    assert all(u.params["search"] == "llama" for u in seen)


async def test_arxiv_requires_every_keyword_and_sorts_by_date_for_latest():
    seen: list[httpx.URL] = []
    sources = _sources(seen)
    await sources["arxiv"](parse_query("mixture of experts routing"))
    await sources["arxiv"](parse_query("latest mixture of experts routing"))
    first, second = seen
    assert first.params["search_query"] == "all:mixture AND all:experts AND all:routing"
    assert first.params["sortBy"] == "relevance"
    assert second.params["sortBy"] == "submittedDate"


async def test_hacker_news_wants_points_and_uses_date_order_for_latest():
    seen: list[httpx.URL] = []
    sources = _sources(seen)
    await sources["hacker_news"](parse_query("rust agents"))
    await sources["hacker_news"](parse_query("latest rust agents"))
    assert seen[0].path == "/api/v1/search" and seen[1].path == "/api/v1/search_by_date"
    assert all(u.params["numericFilters"] == "points>=20" for u in seen)
    assert all(u.params["query"] == "rust agents" for u in seen)


async def test_github_only_looks_at_repos_pushed_in_the_last_year():
    seen: list[httpx.URL] = []
    sources = _sources(seen)
    await sources["github"](parse_query("vector database"))
    await sources["github"](parse_query("newest vector database"))
    q = seen[0].params["q"]
    assert q.startswith("vector database in:name,description,topics pushed:>2025-12-14")
    assert [u.params["sort"] for u in seen] == ["stars", "updated"]
