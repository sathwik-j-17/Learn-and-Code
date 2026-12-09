import asyncio

import pytest
from httpx import AsyncClient

from app.core.scheduler import build_scheduler, next_run_time, scheduled_ingest
from app.domain.entities import LlmUsage


@pytest.mark.asyncio
async def test_pipeline_open_without_token(client: AsyncClient):
    assert (await client.post("/api/v1/pipeline/run")).status_code == 200
    health = (await client.get("/health")).json()
    assert health["pipeline_protected"] is False


@pytest.mark.asyncio
async def test_pipeline_requires_token_when_configured(client: AsyncClient, container):
    container.settings.pipeline_token = "s3cret"
    assert (await client.post("/api/v1/pipeline/run")).status_code == 401
    wrong = await client.post("/api/v1/pipeline/run", headers={"X-Pipeline-Token": "nope"})
    assert wrong.status_code == 401
    ok = await client.post("/api/v1/pipeline/run", headers={"X-Pipeline-Token": "s3cret"})
    assert ok.status_code == 200
    assert (await client.get("/api/v1/ops/usage")).status_code == 401
    assert (await client.get("/health")).json()["pipeline_protected"] is True


@pytest.mark.asyncio
async def test_pipeline_rejects_overlapping_runs(client: AsyncClient, container):
    async with container.ingest_lock:
        busy = await client.post("/api/v1/pipeline/run")
    assert busy.status_code == 409


@pytest.mark.asyncio
async def test_scheduled_ingest_runs_and_skips_when_busy(container):
    await scheduled_ingest(container)
    assert len(await container.raw_items.list_recent(10)) == 4
    async with container.ingest_lock:
        await scheduled_ingest(container)  # skipped quietly, no exception


@pytest.mark.asyncio
async def test_scheduler_registers_interval_job(container):
    container.settings.ingest_interval_minutes = 30
    container.settings.scheduler_run_on_startup = False
    scheduler = build_scheduler(container)
    scheduler.start(paused=True)
    try:
        job = scheduler.get_job("ingest")
        assert job is not None
        assert job.max_instances == 1
        assert job.trigger.interval.total_seconds() == 1800
        assert next_run_time(scheduler) is not None
    finally:
        scheduler.shutdown(wait=False)
    await asyncio.sleep(0)


@pytest.mark.asyncio
async def test_usage_endpoint_reports_llm_cost(client: AsyncClient, container):
    container.usage.record(
        LlmUsage(
            provider="hf_router",
            model="google/gemma-3-4b-it",
            operation="summary",
            input_tokens=2000,
            output_tokens=500,
            cost_usd=0.00015,
        )
    )
    body = (await client.get("/api/v1/ops/usage")).json()
    assert body["total_calls"] == 1
    assert body["total_cost_usd"] == pytest.approx(0.00015)
    assert body["by_model"][0]["model"] == "google/gemma-3-4b-it"
