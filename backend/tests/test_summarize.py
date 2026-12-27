import asyncio

import pytest

from app.adapters.llm import MockLlmClient
from app.application.dto import SummaryGenerationError, SummaryNotReadyError
from app.core.container import AppContainer
from app.domain.entities import RawItemRecord, utc_now
from app.domain.enums import ProcessingStatus, SourceType


def _raw(item_id: str = "r1", extract: str = "Abstract about a new LLM.") -> RawItemRecord:
    return RawItemRecord(
        id=item_id,
        source_name="arXiv",
        source_type=SourceType.ARXIV,
        title="Paper",
        url=f"https://arxiv.org/abs/{item_id}",
        extracted_content=extract,
        content_hash=f"hash-{item_id}",
        processing_status=ProcessingStatus.COLLECTED,
        collected_at=utc_now(),
    )


class SlowMock(MockLlmClient):
    async def explain(self, item):  # noqa: ANN001, ANN201
        await asyncio.sleep(0.05)
        return await super().explain(item)


class FailingLlm(MockLlmClient):
    async def explain(self, item):  # noqa: ANN001, ANN201
        raise RuntimeError("provider down")


@pytest.mark.asyncio
async def test_concurrent_opens_call_llm_once(container: AppContainer):
    container.llm = SlowMock()
    await container.raw_items.save(_raw())
    use_case = container.summarize_item()
    results = await asyncio.gather(*(use_case.execute("r1") for _ in range(5)))
    assert container.llm.explain_calls == 1
    assert sum(1 for r in results if not r.cached) == 1
    assert len({r.discovery.id for r in results}) == 1


@pytest.mark.asyncio
async def test_cache_invalidates_when_content_changes(container: AppContainer):
    raw = _raw()
    await container.raw_items.save(raw)
    first = await container.summarize_item().execute("r1")
    assert not first.cached
    raw.content_hash = "changed"
    second = await container.summarize_item().execute("r1")
    assert not second.cached
    assert container.llm.explain_calls == 2
    assert second.discovery.id == first.discovery.id  # same cache slot, regenerated


@pytest.mark.asyncio
async def test_failure_marks_item_and_allows_retry(container: AppContainer):
    await container.raw_items.save(_raw())
    container.llm = FailingLlm()
    with pytest.raises(SummaryGenerationError):
        await container.summarize_item().execute("r1")
    assert (await container.raw_items.get("r1")).processing_status == ProcessingStatus.FAILED
    container.llm = MockLlmClient()
    ok = await container.summarize_item().execute("r1")
    assert not ok.cached
    assert (await container.raw_items.get("r1")).processing_status == ProcessingStatus.EXPLAINED


@pytest.mark.asyncio
async def test_summary_failure_returns_502(auth_client, container):
    await container.raw_items.save(_raw())
    container.llm = FailingLlm()
    response = await auth_client.post("/api/v1/items/r1/summarize")
    assert response.status_code == 502


@pytest.mark.asyncio
async def test_thin_item_fetches_article_before_summarising(container: AppContainer):
    class FakeFetcher:
        async def fetch_text(self, url: str) -> str:
            return "Fetched body of the blog post with real details. " * 20

    container.fetcher = FakeFetcher()
    await container.raw_items.save(_raw(extract=""))
    outcome = await container.summarize_item().execute("r1")
    assert "Fetched body" in " ".join(outcome.discovery.key_points)
    assert outcome.discovery.source_links[0] == "https://arxiv.org/abs/r1"


@pytest.mark.asyncio
async def test_known_facts_override_the_models_facts(container: AppContainer):
    raw = _raw()
    raw.metrics = {"upvotes": 9.0}
    raw.extra = {"authors": "Real Author"}
    raw.source_type = SourceType.HF_DAILY_PAPERS

    class LyingLlm(MockLlmClient):
        async def explain(self, item):  # noqa: ANN001, ANN201
            result = await super().explain(item)
            result.facts = {"authors": "Invented", "Best result": "93%"}
            return result

    container.llm = LyingLlm()
    await container.raw_items.save(raw)
    outcome = await container.summarize_item().execute("r1")
    facts = outcome.discovery.facts
    assert facts["Authors"] == "Real Author" and facts["Upvotes"] == "9"
    assert facts["Best result"] == "93%"
    assert "authors" not in facts  # the model's label is replaced, not duplicated
    assert outcome.discovery.kind == "paper"


@pytest.mark.asyncio
async def test_deep_dive_needs_a_summary_then_is_generated_once(container: AppContainer):
    await container.raw_items.save(_raw())
    use_case = container.deep_dive_item()
    with pytest.raises(SummaryNotReadyError):
        await use_case.execute("r1")
    await container.summarize_item().execute("r1")
    assert await use_case.cached("r1") is None

    text, cached = await use_case.execute("r1")
    assert not cached and "Abstract about a new LLM" in text
    again, cached_again = await use_case.execute("r1")
    assert cached_again and again == text
    assert container.llm.chat_calls == 1
    assert (await use_case.cached("r1")).deep_dive == text
