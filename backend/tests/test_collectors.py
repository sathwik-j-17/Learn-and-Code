"""Collector parsing tests against saved real responses (Dec 2026). No live network."""

import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from app.adapters.collectors import (
    LIVE_SOURCES,
    ArxivCollector,
    GitHubSearchCollector,
    HackerNewsCollector,
    HfDailyPapersCollector,
    HfTrendingCollector,
    HttpxFetcher,
    build_collectors,
    build_live_collectors,
)
from app.adapters.collectors.http import RateGate
from app.adapters.collectors.hugging_face import build_hf_blog_collector
from app.adapters.collectors.lab_feeds import build_lab_feed_collector
from app.adapters.collectors.rss import parse_datetime, parse_feed
from app.adapters.fetch.article import HttpArticleFetcher, extract_article_text
from app.adapters.persistence import InMemoryRawItemRepository
from app.application.ingest import RunIngest
from app.core.settings import Settings
from app.domain.enums import SourceType

FIXTURES = Path(__file__).parent / "fixtures"


def fixture_text(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def fixture_json(name: str) -> Any:  # noqa: ANN401
    return json.loads(fixture_text(name))


class FakeHttp:
    """Routes URLs (by substring) to fixture payloads and records calls."""

    def __init__(self, routes: dict[str, Any]) -> None:
        self.routes = routes
        self.calls: list[tuple[str, dict | None]] = []

    def _match(self, url: str) -> Any:  # noqa: ANN401
        for key, value in self.routes.items():
            if key in url:
                if isinstance(value, Exception):
                    raise value
                return value
        raise httpx.ConnectError(f"no route for {url}")

    async def get_json(self, url: str, params: dict | None = None) -> Any:  # noqa: ANN401
        self.calls.append((url, params))
        return self._match(url)

    async def get_text(self, url: str, params: dict | None = None) -> str:
        self.calls.append((url, params))
        return self._match(url)


@pytest.mark.asyncio
async def test_hf_daily_papers_parses_fixture():
    http = FakeHttp({"daily_papers": fixture_json("hf_daily_papers.json")})
    items = await HfDailyPapersCollector(http, limit=5).collect()
    assert len(items) == 2
    first = items[0]
    assert first.source_type == SourceType.HF_DAILY_PAPERS
    assert first.url.startswith("https://huggingface.co/papers/")
    assert first.title == "A Simple World Action Model"
    assert len(first.extracted_content) > 100  # abstract, extractive
    assert first.metrics["upvotes"] >= 0
    assert first.extra["pdf_url"].startswith("https://arxiv.org/pdf/")
    assert first.published_at is not None
    assert http.calls[0][1] == {"limit": 5}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("kind", "fixture", "source_type", "url_prefix"),
    [
        ("models", "hf_models.json", SourceType.HF_MODELS, "https://huggingface.co/"),
        ("datasets", "hf_datasets.json", SourceType.HF_DATASETS, "https://huggingface.co/datasets/"),
        ("spaces", "hf_spaces.json", SourceType.HF_SPACES, "https://huggingface.co/spaces/"),
    ],
)
async def test_hf_trending_parses_fixture(kind, fixture, source_type, url_prefix):
    http = FakeHttp({f"/api/{kind}": fixture_json(fixture)})
    items = await HfTrendingCollector(http, kind, limit=5).collect()
    assert items
    assert all(i.source_type == source_type for i in items)
    assert all(i.url.startswith(url_prefix) for i in items)
    assert all(i.metrics["trending_score"] > 0 for i in items)
    assert all(i.published_at is None for i in items)  # "trending now"
    assert all(i.extracted_content for i in items)
    assert http.calls[0][1] == {"sort": "trendingScore", "limit": 5}


@pytest.mark.asyncio
async def test_hf_blog_rss_is_title_only():
    http = FakeHttp({"blog/feed.xml": fixture_text("hf_blog.xml")})
    items = await build_hf_blog_collector(http).collect()
    assert len(items) == 2
    assert items[0].source_type == SourceType.HF_BLOG
    assert items[0].title.startswith("Can Your Agent's Memory")
    assert items[0].extracted_content == ""
    assert items[0].published_at is not None


@pytest.mark.asyncio
async def test_openai_news_rss():
    http = FakeHttp({"openai.com": fixture_text("openai_news.xml")})
    items = await build_lab_feed_collector("openai_news", http).collect()
    assert len(items) == 2
    assert items[0].source_type == SourceType.OPENAI_BLOG
    assert "Mazda" in items[0].title
    assert items[0].extracted_content
    assert items[0].tags == ["AI Adoption"]


@pytest.mark.asyncio
async def test_deepmind_rss_empty_description():
    http = FakeHttp({"deepmind.google": fixture_text("deepmind_blog.xml")})
    items = await build_lab_feed_collector("deepmind_blog", http).collect()
    assert items
    assert items[0].source_type == SourceType.DEEPMIND_BLOG
    assert items[0].extracted_content == ""


@pytest.mark.asyncio
async def test_google_research_rss_drops_category_description():
    http = FakeHttp({"research.google": fixture_text("google_research_blog.xml")})
    items = await build_lab_feed_collector("google_research_blog", http).collect()
    assert items
    for item in items:
        assert item.extracted_content not in item.tags or item.extracted_content == ""


@pytest.mark.asyncio
async def test_meta_engineering_rss_filters_non_ai_posts():
    http = FakeHttp({"engineering.fb.com": fixture_text("meta_engineering.xml")})
    items = await build_lab_feed_collector("meta_engineering", http).collect()
    titles = [i.title for i in items]
    assert not any("Velox" in t for t in titles)  # data infra, not AI
    assert any("AI Agents" in t for t in titles)
    assert all("<" not in i.extracted_content for i in items)


@pytest.mark.asyncio
async def test_arxiv_parses_atom_and_respects_gate():
    http = FakeHttp({"export.arxiv.org": fixture_text("arxiv.xml")})
    gate = RateGate(min_interval_seconds=0)
    items = await ArxivCollector(http, categories=["cs.AI", "cs.CL"], gate=gate).collect()
    assert len(items) == 2
    first = items[0]
    assert first.source_type == SourceType.ARXIV
    assert first.url == "https://arxiv.org/abs/2612.13684"  # version stripped
    assert first.extra["pdf_url"] == "https://arxiv.org/pdf/2612.13684"
    assert "full-duplex" in first.extracted_content
    url, params = http.calls[0]
    assert url.startswith("https://")
    assert params["search_query"] == "cat:cs.AI OR cat:cs.CL"


@pytest.mark.asyncio
async def test_rate_gate_spaces_requests(monkeypatch):
    sleeps: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)

    monkeypatch.setattr("app.adapters.collectors.http.asyncio.sleep", fake_sleep)
    gate = RateGate(min_interval_seconds=3.0)
    await gate.wait()
    await gate.wait()
    assert sleeps and 2.5 < sleeps[0] <= 3.0


@pytest.mark.asyncio
async def test_hacker_news_merges_queries_and_filters():
    payload = fixture_json("hn_algolia.json")
    off_topic = {
        "objectID": "1",
        "title": "My favourite sourdough recipe",
        "url": "https://example.com/bread",
        "points": 999,
        "num_comments": 5,
        "created_at_i": 1796826213,
    }
    payload = {"hits": [*payload["hits"], off_topic]}
    http = FakeHttp({"hn.algolia.com": payload})
    collector = HackerNewsCollector(http, queries=["LLM", "AI agents"], min_points=1)
    items = await collector.collect()
    assert items
    assert len(http.calls) == 2
    assert "points>=1" in http.calls[0][1]["numericFilters"]
    assert not any("sourdough" in i.title for i in items)
    ids = [i.external_id for i in items]
    assert len(ids) == len(set(ids))  # merged across queries
    for item in items:
        assert item.extra["discussion_url"].startswith("https://news.ycombinator.com/item?id=")
        assert "points" in item.metrics


@pytest.mark.asyncio
async def test_hacker_news_raises_only_when_all_queries_fail():
    http = FakeHttp({"hn.algolia.com": httpx.ReadTimeout("slow")})
    with pytest.raises(RuntimeError):
        await HackerNewsCollector(http, queries=["LLM"]).collect()


@pytest.mark.asyncio
async def test_github_search_parses_and_queries_per_topic():
    http = FakeHttp({"api.github.com": fixture_json("github_search.json")})
    items = await GitHubSearchCollector(http, topics=["llm", "ai-agents"]).collect()
    assert len(http.calls) == 2
    assert http.calls[0][1]["q"].startswith("topic:llm created:>")
    assert items[0].source_type == SourceType.GITHUB_SEARCH
    assert items[0].metrics["stars"] >= items[-1].metrics["stars"]
    assert items[0].url.startswith("https://github.com/")
    assert "Topics:" in items[0].extracted_content


def test_parse_feed_handles_atom_and_dates():
    entries = parse_feed(fixture_text("arxiv.xml"))
    assert len(entries) == 2
    assert entries[0].link.startswith("https://arxiv.org/abs/")
    assert parse_datetime("Wed, 09 Dec 2026 16:00:00 GMT").year == 2026
    assert parse_datetime("2026-12-09T14:23:33Z").tzinfo is not None
    assert parse_datetime("not a date") is None


def test_build_live_collectors_respects_enabled_sources():
    settings = Settings(enabled_sources="arxiv,hacker_news,unknown")
    names = [c.name for c in build_live_collectors(settings, http=FakeHttp({}))]
    assert names == ["hacker_news", "arxiv"]
    all_names = [c.name for c in build_live_collectors(Settings(), http=FakeHttp({}))]
    assert all_names == list(LIVE_SOURCES)
    stub = build_collectors(Settings(collector_mode="stub"))
    assert len(stub) == 4


@pytest.mark.asyncio
async def test_live_ingest_isolates_failures_and_dedupes():
    """End-to-end over fixtures: one source down, the rest still ingest; rerun dedupes."""
    http = FakeHttp(
        {
            "daily_papers": fixture_json("hf_daily_papers.json"),
            "openai.com": httpx.ReadTimeout("timed out"),
            "export.arxiv.org": fixture_text("arxiv.xml"),
        }
    )
    settings = Settings(enabled_sources="hf_daily_papers,openai_news,arxiv")
    collectors = build_live_collectors(settings, http=http)
    for c in collectors:
        if isinstance(c, ArxivCollector):
            c._gate = RateGate(0)  # noqa: SLF001 - no sleeping in tests
    repo = InMemoryRawItemRepository()
    first = await RunIngest(collectors, repo).execute()
    by_name = {s.source_name: s for s in first.sources}
    assert by_name["openai_news"].errors
    assert by_name["hf_daily_papers"].created == 2
    assert by_name["arxiv"].created == 2
    second = await RunIngest(collectors, repo).execute()
    assert second.total_created == 0


@pytest.mark.asyncio
async def test_httpx_fetcher_sends_host_scoped_token_and_times_out():
    seen: dict[str, str | None] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen[request.url.host] = request.headers.get("Authorization")
        if request.url.host == "slow.example.com":
            raise httpx.ReadTimeout("slow", request=request)
        return httpx.Response(200, json={"ok": True})

    fetcher = HttpxFetcher(
        host_tokens={"huggingface.co": "hf_secret"}, transport=httpx.MockTransport(handler)
    )
    assert await fetcher.get_json("https://huggingface.co/api/models") == {"ok": True}
    assert await fetcher.get_json("https://api.github.com/x") == {"ok": True}
    assert seen["huggingface.co"] == "Bearer hf_secret"
    assert seen["api.github.com"] is None  # token never leaks to other hosts
    with pytest.raises(httpx.ReadTimeout):
        await fetcher.get_json("https://slow.example.com/")


def test_extract_article_text_prefers_article_block():
    html = (
        "<html><head><meta name='description' content='Meta description here.'></head>"
        "<body><nav>Home About Blog</nav><article><h1>Title</h1>"
        "<p>This is the first real paragraph of the article body text.</p>"
        "<p>And this is the second paragraph, which also has enough words.</p>"
        "</article><footer>Copyright</footer></body></html>"
    )
    text = extract_article_text(html)
    assert "first real paragraph" in text
    assert "Home About" not in text
    assert extract_article_text("<html><head><meta property='og:description' "
                                "content='Only meta.'></head><body></body></html>") == "Only meta."


@pytest.mark.asyncio
async def test_article_fetcher_refuses_private_hosts():
    http = FakeHttp({"": "<article><p>" + "secret " * 20 + "</p></article>"})
    fetcher = HttpArticleFetcher(http)
    assert await fetcher.fetch_text("http://127.0.0.1:8000/admin") == ""
    assert await fetcher.fetch_text("http://localhost/x") == ""
    assert await fetcher.fetch_text("file:///etc/passwd") == ""
    assert http.calls == []


@pytest.mark.asyncio
async def test_article_fetcher_refuses_redirect_to_private_host(monkeypatch):
    async def fake_public(url: str) -> bool:
        return url.startswith("https://public.example")

    monkeypatch.setattr("app.adapters.fetch.article.is_public_http_url", fake_public)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "public.example":
            return httpx.Response(302, headers={"Location": "http://127.0.0.1/secret"})
        return httpx.Response(200, text="<p>should never be fetched from loopback</p>")

    fetcher = HttpArticleFetcher(
        HttpxFetcher(transport=httpx.MockTransport(handler), max_bytes=3_000_000)
    )
    assert await fetcher.fetch_text("https://public.example/article") == ""
