import pytest

from app.adapters.collectors.hugging_face import HfDailyPapersCollector
from app.adapters.persistence.documents import IngestRunDocument
from app.adapters.persistence.mappers import run_doc_to_entity
from app.application.ingest import RunIngest, store_item
from app.core.container import AppContainer
from app.domain.entities import CollectedItem, IngestRunRecord, utc_now
from app.domain.enums import SourceType


def test_hf_daily_papers_rejects_non_list_payload():
    with pytest.raises(ValueError, match="non-list"):
        HfDailyPapersCollector(http=None, limit=5).parse({"error": "nope"})  # type: ignore[arg-type]


def test_ingest_run_mapper_keeps_generated_run_id():
    started = utc_now()
    doc = IngestRunDocument.model_construct(
        run_id="run-123",
        trigger="api",
        started_at=started,
        finished_at=started,
        duration_ms=1,
        ok=True,
        total_created=0,
    )
    assert run_doc_to_entity(doc).id == "run-123"


@pytest.mark.asyncio
async def test_duplicate_refresh_updates_title_and_extract(container: AppContainer):
    first = CollectedItem(
        source_name="Hacker News",
        source_type=SourceType.HACKER_NEWS,
        title="Old title",
        url="https://example.com/refresh",
        extracted_content="Old extract about LLM agents.",
    )
    stored, created = await store_item(container.raw_items, first)
    assert created
    updated = CollectedItem(
        source_name="Hacker News",
        source_type=SourceType.HACKER_NEWS,
        title="New title",
        url="https://example.com/refresh",
        extracted_content="New extract about LLM agents.",
        metrics={"points": 40},
    )
    record, created_again = await store_item(container.raw_items, updated)
    assert created_again is False
    assert record.title == "New title"
    assert "New extract" in record.extracted_content
    assert record.metrics["points"] == 40


@pytest.mark.asyncio
async def test_ingest_records_partial_collector_errors(container: AppContainer):
    class Partial:
        name = "partial"
        partial_errors = ["topic llm failed"]

        async def collect(self):
            return [
                CollectedItem(
                    source_name="GitHub",
                    source_type=SourceType.GITHUB_SEARCH,
                    title="acme/ok",
                    url="https://github.com/acme/ok",
                    extracted_content="A repo",
                )
            ]

    result = await RunIngest([Partial()], container.raw_items).execute()
    assert result.sources[0].created == 1
    assert result.sources[0].errors == ["topic llm failed"]
    assert result.sources[0].status == "error"


@pytest.mark.asyncio
async def test_pipeline_run_id_is_returned(container: AppContainer):
    result = await container.run_ingest_exclusive(trigger="api")
    assert result.run_id
    stored = await container.ingest_runs.list_recent(1)
    # In-memory repo keeps the same IngestRunRecord the container wrote.
    assert stored[0].id == result.run_id
    _ = IngestRunRecord  # imported for the mapper test above
