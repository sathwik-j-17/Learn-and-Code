"""Optional free-tier extras: Tavily web search and Semantic Scholar related papers."""

import json
from datetime import datetime, timezone

import httpx
import pytest
from httpx import AsyncClient

from app.adapters.collectors.http import RateGate
from app.adapters.llm import InMemoryTokenLedger
from app.adapters.related import SemanticScholarClient
from app.adapters.search.tavily import TavilySearch, parse_tavily
from app.application.quota import Allowance
from app.application.related import RelatedPapers, arxiv_id_of
from app.application.search import LiveSearch
from app.core.container import AppContainer
from app.domain.entities import CollectedItem, RawItemRecord, utc_now
from app.domain.enums import ProcessingStatus, SourceType
from app.domain.errors import QuotaExceededError
from app.domain.query import ParsedQuery

KEY = "tvly-test-secret-key"
TAVILY_PAYLOAD = {
    "results": [
        {
            "title": "Speculative decoding explained",
            "url": "https://www.example.com/post",
            "content": "<p>How draft models speed up   inference.</p>",
            "published_date": "2026-12-01T09:00:00Z",
        },
        {"title": "", "url": "https://bad.example/none", "content": "no title"},
        {"title": "Not a web url", "url": "javascript:alert(1)", "content": "x"},
    ]
}


def _clock(year: int, month: int, day: int):
    return lambda: datetime(year, month, day, tzinfo=timezone.utc)


# --- allowance -----------------------------------------------------------------------------


async def test_allowance_counts_before_the_call_and_stops_at_the_cap():
    allowance = Allowance(InMemoryTokenLedger(), "tavily", 2, "month", clock=_clock(2026, 12, 14))
    assert await allowance.take() == 1
    assert await allowance.take() == 2
    with pytest.raises(QuotaExceededError) as caught:
        await allowance.take()
    assert (caught.value.used, caught.value.cap) == (2, 2)
    assert await allowance.used() == 2  # a refused call is not counted


async def test_allowance_resets_with_the_period_and_zero_means_off():
    ledger = InMemoryTokenLedger()
    december = Allowance(ledger, "tavily", 1, "month", clock=_clock(2026, 12, 31))
    await december.take()
    january = Allowance(ledger, "tavily", 1, "month", clock=_clock(2027, 1, 1))
    assert await january.used() == 0 and await january.take() == 1
    daily = Allowance(ledger, "semantic_scholar", 1, "day", clock=_clock(2026, 12, 14))
    await daily.take()
    next_day = Allowance(ledger, "semantic_scholar", 1, "day", clock=_clock(2026, 12, 15))
    assert await next_day.used() == 0
    with pytest.raises(QuotaExceededError):
        await Allowance(ledger, "x", 0).take()


# --- Tavily ---------------------------------------------------------------------------------


def _tavily(seen: list[httpx.Request], cap: int = 5, status: int = 200) -> TavilySearch:
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(status, json=TAVILY_PAYLOAD)

    allowance = Allowance(InMemoryTokenLedger(), "tavily", cap, "month")
    return TavilySearch(
        KEY, allowance, max_results=3, transport=httpx.MockTransport(handler)
    )


async def test_tavily_sends_a_cheap_basic_search_with_the_key_in_the_header_only():
    seen: list[httpx.Request] = []
    items = await _tavily(seen).search("how does speculative decoding work")
    request = seen[0]
    body = json.loads(request.content)
    assert request.headers["authorization"] == f"Bearer {KEY}"
    assert KEY not in str(request.url) and KEY not in request.content.decode()
    assert body["search_depth"] == "basic" and body["auto_parameters"] is False
    assert body["max_results"] == 3 and body["include_answer"] is False
    assert [i.title for i in items] == ["Speculative decoding explained"]
    item = items[0]
    assert item.source_type == SourceType.WEB_SEARCH and item.source_name == "Web (example.com)"
    assert item.extracted_content == "How draft models speed up inference."
    assert item.published_at is not None and item.published_at.year == 2026


async def test_tavily_refuses_at_the_cap_without_calling_out():
    seen: list[httpx.Request] = []
    tavily = _tavily(seen, cap=1)
    await tavily.search("one")
    with pytest.raises(QuotaExceededError):
        await tavily.search("two")
    assert len(seen) == 1


async def test_a_failed_tavily_call_still_counts_and_raises():
    seen: list[httpx.Request] = []
    tavily = _tavily(seen, status=500)
    with pytest.raises(httpx.HTTPStatusError):
        await tavily.search("one")
    assert await tavily._allowance.used() == 1  # noqa: SLF001


def test_parse_tavily_tolerates_junk():
    assert parse_tavily({}, 5) == []
    assert parse_tavily({"results": [{"title": "x"}]}, 5) == []


async def test_web_search_reports_a_used_up_allowance_and_keeps_other_sources(
    container: AppContainer,
):
    seen: list[httpx.Request] = []
    tavily = _tavily(seen, cap=1)

    async def tavily_source(query: ParsedQuery) -> list[CollectedItem]:
        return await tavily.search(query.raw)

    async def other(query: ParsedQuery) -> list[CollectedItem]:
        return [
            CollectedItem(
                source_name="HN",
                source_type=SourceType.HACKER_NEWS,
                title=f"{query.raw} item",
                url=f"https://hn.example/{query.raw}",
                extracted_content="text",
            )
        ]

    live = LiveSearch({"tavily": tavily_source, "other": other}, container.raw_items)
    first = await live.execute("alpha")
    assert {o.name: o.status for o in first.sources} == {"tavily": "ok", "other": "ok"}
    second = await live.execute("beta")
    assert {o.name: o.status for o in second.sources} == {"tavily": "limit", "other": "ok"}
    assert {i.origin for i in second.items} == {"web"}


async def test_quota_endpoint_shows_used_and_cap_or_nothing(
    auth_client: AsyncClient, container: AppContainer
):
    assert (await auth_client.get("/api/v1/search/web/quota")).json() == {"quotas": []}
    allowance = Allowance(InMemoryTokenLedger(), "tavily", 800, "month")
    await allowance.take()
    container.allowances["tavily"] = allowance
    body = (await auth_client.get("/api/v1/search/web/quota")).json()
    assert body == {"quotas": [{"name": "tavily", "used": 1, "cap": 800, "period": "month"}]}


# --- Semantic Scholar -----------------------------------------------------------------------

S2_PAYLOAD = {
    "recommendedPapers": [
        {
            "paperId": "a",
            "title": "Medusa: simple LLM inference acceleration",
            "url": "https://www.semanticscholar.org/paper/a",
            "year": 2024,
            "citationCount": 321,
            "tldr": {"text": "Adds extra decoding heads."},
        },
        {"paperId": "b", "title": "No link", "url": ""},
    ]
}


def _paper(
    extra: dict[str, str] | None = None, url: str = "https://huggingface.co/papers/2401.1"
) -> RawItemRecord:
    return RawItemRecord(
        id="p1",
        source_name="Hugging Face Daily Papers",
        source_type=SourceType.HF_DAILY_PAPERS,
        title="A paper",
        url=url,
        extracted_content="abstract",
        content_hash="h",
        processing_status=ProcessingStatus.COLLECTED,
        collected_at=utc_now(),
        extra=extra if extra is not None else {"arxiv_id": "2401.12345"},
    )


def _s2(seen: list[httpx.Request], cap: int = 5, status: int = 200) -> SemanticScholarClient:
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(status, json=S2_PAYLOAD)

    return SemanticScholarClient(
        "s2-secret",
        Allowance(InMemoryTokenLedger(), "semantic_scholar", cap, "day"),
        gate=RateGate(0),
        transport=httpx.MockTransport(handler),
    )


def test_arxiv_id_comes_from_extra_or_the_url_and_only_for_papers():
    assert arxiv_id_of(_paper()) == "2401.12345"
    assert arxiv_id_of(_paper(extra={}, url="https://arxiv.org/abs/2312.00001v2")) == "2312.00001"
    assert arxiv_id_of(_paper(extra={}, url="https://example.com/x")) is None
    news = _paper()
    news.source_type = SourceType.OPENAI_BLOG
    assert arxiv_id_of(news) is None


async def test_related_papers_are_fetched_once_and_cached():
    seen: list[httpx.Request] = []
    related = RelatedPapers(_s2(seen), limit=5)
    first = await related.execute(_paper())
    again = await related.execute(_paper())
    assert first.status == again.status == "ok" and len(seen) == 1
    request = seen[0]
    assert request.url.path.endswith("/forpaper/arXiv:2401.12345")
    assert request.headers["x-api-key"] == "s2-secret" and "s2-secret" not in str(request.url)
    assert [p.title for p in first.papers] == ["Medusa: simple LLM inference acceleration"]
    paper = first.papers[0]
    assert (paper.year, paper.citations, paper.tldr) == (2024, 321, "Adds extra decoding heads.")


async def test_related_papers_degrade_quietly():
    assert (await RelatedPapers(None).execute(_paper())).status == "off"
    seen: list[httpx.Request] = []
    not_arxiv = _paper(extra={}, url="https://x.io")
    assert (await RelatedPapers(_s2(seen)).execute(not_arxiv)).status == "none"
    assert seen == []
    assert (await RelatedPapers(_s2([], status=500)).execute(_paper())).status == "error"
    limited = RelatedPapers(_s2([], cap=0))
    assert (await limited.execute(_paper())).status == "limit"
    assert (await RelatedPapers(_s2([], status=404)).execute(_paper())).papers == []


async def test_related_endpoint_is_off_without_a_key_and_works_with_one(
    auth_client: AsyncClient, container: AppContainer
):
    await container.raw_items.save(_paper())
    related = (await auth_client.get("/api/v1/items/p1/related")).json()
    assert related == {"status": "off", "papers": []}
    container.related_papers = RelatedPapers(_s2([]))
    body = (await auth_client.get("/api/v1/items/p1/related")).json()
    assert body["status"] == "ok" and body["papers"][0]["citations"] == 321
    assert (await auth_client.get("/api/v1/items/missing/related")).status_code == 404
