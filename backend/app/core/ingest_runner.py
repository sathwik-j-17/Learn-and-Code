"""Exclusive ingest orchestration shared by the scheduler and the pipeline route."""

from __future__ import annotations

import logging
import time
from datetime import datetime
from typing import TYPE_CHECKING
from uuid import uuid4

from app.application.dto import PipelineRunResult
from app.application.schedule import due_sources, parse_intervals
from app.domain.entities import IngestRunRecord, utc_now

if TYPE_CHECKING:
    from app.core.container import AppContainer

logger = logging.getLogger(__name__)


class IngestAlreadyRunningError(RuntimeError):
    """A pipeline run (manual or scheduled) is already in progress."""


async def run_ingest_exclusive(
    container: AppContainer, trigger: str, force: bool = False
) -> PipelineRunResult:
    if container.ingest_lock.locked():
        raise IngestAlreadyRunningError("An ingest run is already in progress")
    async with container.ingest_lock:
        started_at = utc_now()
        clock = time.perf_counter()
        history: list[IngestRunRecord] = []
        try:
            history = list(await container.ingest_runs.list_recent(60))
        except Exception:  # noqa: BLE001 - no history means "collect everything"
            logger.warning("ingest history unavailable; collecting all sources")
        due = due_sources(
            [c.name for c in container.collectors],
            parse_intervals(container.settings.source_min_interval_minutes),
            history,
            started_at,
            force=force,
        )
        logger.info(
            "ingest_start trigger=%s force=%s due=%d/%d",
            trigger,
            force,
            len(due),
            len(container.collectors),
        )
        result = await container.run_ingest().execute(due=due)
        if container.embedder is not None:
            await container.embed_pending().execute()  # never raises
        result.run_id = str(uuid4())
        await record_run(container, trigger, force, started_at, clock, result)
        return result


async def record_run(
    container: AppContainer,
    trigger: str,
    force: bool,
    started_at: datetime,
    clock: float,
    result: PipelineRunResult,
) -> None:
    run = IngestRunRecord(
        id=result.run_id,
        trigger=trigger,
        started_at=started_at,
        finished_at=utc_now(),
        duration_ms=int((time.perf_counter() - clock) * 1000),
        ok=result.ok,
        total_created=result.total_created,
        forced=force,
        sources=[
            {
                "source_name": s.source_name,
                "status": s.status,
                "collected": s.collected,
                "created": s.created,
                "duplicates": s.duplicates,
                "skipped": s.skipped,
                "failed": s.failed,
                "duration_ms": s.duration_ms,
                "errors": [e[:200] for e in s.errors[:3]],
            }
            for s in result.sources
        ],
    )
    try:
        await container.ingest_runs.save(run)
    except Exception:  # noqa: BLE001
        logger.exception("could not save ingest run history")
