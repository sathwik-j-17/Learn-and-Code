"""Which sources are due on this run: per-source minimum intervals, judged from run history.

GitHub Actions calls the pipeline about hourly. Fast-moving sources (HN, lab blogs) are
collected every run; slow ones (arXiv, HF daily papers, GitHub search, HF trending) only
every few hours, which saves HTTP calls and API quota and shortens the run (the service is
awake less). The rule is stateless apart from the stored run history, so it also works
when the free instance has slept or restarted between runs.
"""

from collections.abc import Iterable, Sequence
from datetime import datetime, timedelta

from app.domain.entities import IngestRunRecord

# A run that comes a little early (cron jitter) must not push a source to the next slot.
DUE_SLACK = 0.8


def parse_intervals(text: str) -> dict[str, int]:
    """`"arxiv=180,github_search=180"` -> `{"arxiv": 180, "github_search": 180}` (minutes)."""
    intervals: dict[str, int] = {}
    for part in text.split(","):
        name, sep, minutes = part.partition("=")
        if not sep or not name.strip():
            continue
        try:
            value = int(minutes.strip())
        except ValueError:
            continue
        if value > 0:
            intervals[name.strip()] = value
    return intervals


def due_sources(
    names: Iterable[str],
    intervals: dict[str, int],
    history: Sequence[IngestRunRecord],
    now: datetime,
    *,
    force: bool = False,
) -> set[str]:
    """Names to collect now. No interval, no history, or a failed last try means due."""
    names = list(names)
    if force:
        return set(names)
    due: set[str] = set()
    for name in names:
        minutes = intervals.get(name, 0)
        last_ok = _last_ok(name, history)
        if minutes <= 0 or last_ok is None:
            due.add(name)
        elif now - last_ok >= timedelta(minutes=minutes * DUE_SLACK):
            due.add(name)
    return due


def _last_ok(name: str, history: Sequence[IngestRunRecord]) -> datetime | None:
    """Start time of the newest run in which this source finished without errors."""
    best: datetime | None = None
    for run in history:
        for source in run.sources:
            if source.get("source_name") == name and source.get("status") == "ok":
                if best is None or run.started_at > best:
                    best = run.started_at
    return best
