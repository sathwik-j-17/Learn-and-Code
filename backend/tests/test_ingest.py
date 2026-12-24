from datetime import datetime, timezone

import pytest

from app.application.ingest import RunIngest
from app.core.container import AppContainer
from app.domain.entities import CollectedItem
from app.domain.enums import ProcessingStatus, SourceType


class _ListCollector:
    def __init__(self, name: str, items: list[CollectedItem]) -> None:
        self.name = name
        self._items = items

    async def collect(self):
        return self._items


class _BrokenCollector:
    name = "broken"

    async def collect(self):
        raise TimeoutError("source timed out")


def _item(url: str, title: str = "LLM agents", points: float = 10) -> CollectedItem:
    return CollectedItem(
        source_name="Hacker News",
        source_type=SourceType.HACKER_NEWS,
        title=title,
        url=url,
        extracted_content="A story about LLM agents.",
        published_at=datetime.now(timezone.utc),
        metrics={"points": points},
    )


@pytest.mark.asyncio
async def test_ingest_stores_raw_items_without_llm(container: AppContainer):
    result = await container.run_ingest().execute()
    assert result.total_created == 4
    assert result.ok
    assert container.llm.explain_calls == 0

    feed = await container.list_feed().execute(limit=10)
    assert len(feed) == 4
    assert all(item.raw.processing_status == ProcessingStatus.COLLECTED for item in feed)
    assert all(item.snippet for item in feed)


@pytest.mark.asyncio
async def test_ingest_skips_duplicates(container: AppContainer):
    use_case = container.run_ingest()
    first = await use_case.execute()
    second = await use_case.execute()
    assert first.total_created == 4
    assert second.total_created == 0
    assert sum(s.duplicates for s in second.sources) == 4


@pytest.mark.asyncio
async def test_ingest_dedupes_by_canonical_url_and_refreshes_metrics(container: AppContainer):
    collectors = [
        _ListCollector("a", [_item("https://example.com/post?utm_source=hn", points=5)]),
        _ListCollector(
            "b", [_item("https://EXAMPLE.com/post", title="Different title", points=99)]
        ),
    ]
    result = await RunIngest(collectors=collectors, raw_items=container.raw_items).execute()
    assert result.total_created == 1
    assert result.sources[1].duplicates == 1
    stored = await container.raw_items.list_recent(10)
    assert len(stored) == 1
    assert stored[0].metrics["points"] == 99


@pytest.mark.asyncio
async def test_ingest_isolates_failing_source(container: AppContainer):
    collectors = [_BrokenCollector(), _ListCollector("ok", [_item("https://example.com/a")])]
    result = await RunIngest(collectors=collectors, raw_items=container.raw_items).execute()
    assert result.total_created == 1
    assert not result.ok
    assert "TimeoutError" in result.sources[0].errors[0]


@pytest.mark.asyncio
async def test_ingest_skips_items_without_title_or_url(container: AppContainer):
    collectors = [_ListCollector("x", [_item(""), _item("https://example.com/b", title=" ")])]
    result = await RunIngest(collectors=collectors, raw_items=container.raw_items).execute()
    assert result.total_created == 0
    assert result.sources[0].skipped == 2


@pytest.mark.asyncio
async def test_ingest_skips_non_http_urls(container: AppContainer):
    collectors = [
        _ListCollector(
            "x",
            [
                _item("javascript:alert(1)"),
                _item("https://example.com/ok"),
            ],
        )
    ]
    result = await RunIngest(collectors=collectors, raw_items=container.raw_items).execute()
    assert result.total_created == 1
    assert result.sources[0].skipped == 1
