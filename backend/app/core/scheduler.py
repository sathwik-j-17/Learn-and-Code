"""Periodic ingest with APScheduler (ADR 0001: "Manual first; APScheduler later").

Runs inside the API process. Jobs never overlap (max_instances=1, plus the
container's ingest lock shared with the manual trigger) and missed runs coalesce.
Ingest never calls an LLM, so a scheduled run costs nothing beyond HTTP requests.
"""

import logging
from datetime import datetime, timezone

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from app.core.container import AppContainer
from app.core.ingest_runner import IngestAlreadyRunningError

logger = logging.getLogger(__name__)

JOB_ID = "ingest"


async def scheduled_ingest(container: AppContainer) -> None:
    try:
        result = await container.run_ingest_exclusive(trigger="scheduler")
    except IngestAlreadyRunningError:
        logger.info("scheduled ingest skipped: a run is already in progress")
        return
    except Exception:  # noqa: BLE001 - never kill the scheduler
        logger.exception("scheduled ingest failed")
        return
    logger.info(
        "scheduled ingest done created=%d failing_sources=%s",
        result.total_created,
        [s.source_name for s in result.sources if s.errors],
    )


def build_scheduler(container: AppContainer) -> AsyncIOScheduler:
    settings = container.settings
    scheduler = AsyncIOScheduler(timezone=timezone.utc)
    extra = {}
    if settings.scheduler_run_on_startup:
        extra["next_run_time"] = datetime.now(timezone.utc)
    # Note: passing next_run_time=None would add the job *paused*, so omit it instead.
    scheduler.add_job(
        scheduled_ingest,
        "interval",
        minutes=max(1, settings.ingest_interval_minutes),
        args=[container],
        id=JOB_ID,
        max_instances=1,
        coalesce=True,
        misfire_grace_time=300,
        **extra,
    )
    return scheduler


def next_run_time(scheduler: AsyncIOScheduler | None) -> datetime | None:
    if scheduler is None:
        return None
    job = scheduler.get_job(JOB_ID)
    return job.next_run_time if job else None
