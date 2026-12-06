import pytest

from app.application.ingest import RunIngest
from app.core.container import AppContainer


@pytest.mark.asyncio
async def test_ingest_explains_stub_items(container: AppContainer):
    use_case = RunIngest(
        collectors=container.collectors,
        raw_items=container.raw_items,
        discoveries=container.discoveries,
        llm=container.llm,
        ranker=container.ranker,
    )
    result = await use_case.execute()
    assert result.total_explained == 4
    assert result.ok

    feed = await container.list_feed().execute(limit=10)
    assert len(feed) == 4
    assert all(item.summary_30s for item in feed)


@pytest.mark.asyncio
async def test_ingest_skips_duplicates(container: AppContainer):
    use_case = container.run_ingest()
    first = await use_case.execute()
    second = await use_case.execute()
    assert first.total_explained == 4
    assert second.total_explained == 0
    assert sum(s.duplicates for s in second.sources) == 4
