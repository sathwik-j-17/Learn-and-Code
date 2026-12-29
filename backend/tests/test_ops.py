import asyncio
from datetime import timedelta

import pytest
from httpx import AsyncClient

from app.application.schedule import due_sources, parse_intervals
from app.core.scheduler import build_scheduler, next_run_time, scheduled_ingest
from app.domain.entities import IngestRunRecord, LlmUsage, utc_now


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


def _run(minutes_ago: int, **statuses: str) -> IngestRunRecord:
    started = utc_now() - timedelta(minutes=minutes_ago)
    return IngestRunRecord(
        id=f"run-{minutes_ago}",
        trigger="api",
        started_at=started,
        finished_at=started,
        duration_ms=1,
        ok=True,
        total_created=0,
        sources=[{"source_name": n, "status": s} for n, s in statuses.items()],
    )


def test_parse_intervals_ignores_junk():
    assert parse_intervals("arxiv=180, github_search = 60,bad,x=abc,y=0,=5") == {
        "arxiv": 180,
        "github_search": 60,
    }
    assert parse_intervals("") == {}


def test_due_sources_follows_intervals_and_history():
    now = utc_now()
    intervals = {"arxiv": 180}
    names = ["arxiv", "hacker_news"]
    # Never collected, or no history at all: everything is due.
    assert due_sources(names, intervals, [], now) == {"arxiv", "hacker_news"}
    # arxiv collected 60 min ago: not due; hacker_news has no interval: always due.
    fresh = [_run(60, arxiv="ok", hacker_news="ok")]
    assert due_sources(names, intervals, fresh, now) == {"hacker_news"}
    # An hourly cron that fires a bit early (150 of 180 min) still counts as due.
    assert "arxiv" in due_sources(names, intervals, [_run(150, arxiv="ok")], now)
    # A failed or skipped attempt does not reset the clock.
    failed = [_run(10, arxiv="error"), _run(20, arxiv="not_due"), _run(500, arxiv="ok")]
    assert "arxiv" in due_sources(names, intervals, failed, now)
    # force ignores everything.
    assert due_sources(names, intervals, fresh, now, force=True) == set(names)


@pytest.mark.asyncio
async def test_pipeline_records_runs_and_skips_slow_sources(client: AsyncClient, container):
    container.settings.source_min_interval_minutes = "github_trending=180"
    first = (await client.post("/api/v1/pipeline/run")).json()
    assert first["run_id"] and first["duration_ms"] >= 0
    assert {s["status"] for s in first["sources"]} == {"ok"}
    assert first["total_created"] == 4

    second = (await client.post("/api/v1/pipeline/run")).json()
    by_name = {s["source_name"]: s for s in second["sources"]}
    assert by_name["github_trending"]["status"] == "not_due"
    assert by_name["github_trending"]["collected"] == 0
    assert by_name["hacker_news"]["status"] == "ok"  # no interval: every run

    forced = (await client.post("/api/v1/pipeline/run?force=true")).json()
    assert {s["status"] for s in forced["sources"]} == {"ok"}

    runs = (await client.get("/api/v1/ops/runs")).json()["runs"]
    assert len(runs) == 3
    assert runs[0]["forced"] is True and runs[0]["trigger"] == "api"
    assert runs[0]["sources"][0]["source_name"]


@pytest.mark.asyncio
async def test_health_shows_last_ingest(client: AsyncClient):
    assert (await client.get("/health")).json()["last_ingest"] is None
    await client.post("/api/v1/pipeline/run")
    last = (await client.get("/health")).json()["last_ingest"]
    assert last["ok"] is True and last["total_created"] == 4
    assert last["minutes_ago"] == 0 and last["trigger"] == "api"


@pytest.mark.asyncio
async def test_runs_endpoint_is_protected_and_history_failure_is_harmless(
    client: AsyncClient, container
):
    container.settings.pipeline_token = "s3cret"
    assert (await client.get("/api/v1/ops/runs")).status_code == 401

    class BrokenHistory:
        async def save(self, run):  # noqa: ANN001
            raise RuntimeError("db down")

        async def list_recent(self, limit):  # noqa: ANN001
            raise RuntimeError("db down")

    container.ingest_runs = BrokenHistory()
    headers = {"X-Pipeline-Token": "s3cret"}
    ran = await client.post("/api/v1/pipeline/run", headers=headers)
    assert ran.status_code == 200 and ran.json()["total_created"] == 4  # still collected all
    assert (await client.get("/health")).json()["last_ingest"] is None


@pytest.mark.asyncio
async def test_production_disables_ops_without_token(client, container):
    container.settings.app_env = "production"
    for path in ("/ops/runs", "/ops/usage"):
        assert (await client.get("/api/v1" + path)).status_code == 403
    assert (await client.post("/api/v1/pipeline/run")).status_code == 403
