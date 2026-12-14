from dataclasses import dataclass, field

from app.domain.entities import RankedDiscovery, RawItemRecord


@dataclass
class SourceRunResult:
    source_name: str
    collected: int = 0
    created: int = 0
    duplicates: int = 0
    skipped: int = 0
    failed: int = 0
    duration_ms: int = 0
    errors: list[str] = field(default_factory=list)
    not_due: bool = False  # skipped on purpose: its per-source interval has not elapsed

    @property
    def status(self) -> str:
        if self.not_due:
            return "not_due"
        return "error" if self.errors else "ok"


@dataclass
class PipelineRunResult:
    sources: list[SourceRunResult] = field(default_factory=list)
    total_created: int = 0
    duration_ms: int = 0
    run_id: str = ""

    @property
    def ok(self) -> bool:
        return all(not s.errors for s in self.sources)


@dataclass
class FeedQuery:
    limit: int = 20
    section: str | None = None
    source_type: str | None = None


@dataclass
class SummaryOutcome:
    raw: RawItemRecord
    discovery: RankedDiscovery
    cached: bool


class ItemNotFoundError(LookupError):
    """Raised when a raw item id does not exist."""


class SummaryGenerationError(RuntimeError):
    """Raised when every configured LLM provider failed to summarise an item."""


class SummaryNotReadyError(LookupError):
    """A deep dive was requested for an item that has no (current) summary yet."""


class SummaryBusyError(SummaryGenerationError):
    """The LLM provider is rate limiting us. Transient: the caller should retry shortly."""

    def __init__(self, message: str, retry_after: int) -> None:
        super().__init__(message)
        self.retry_after = retry_after
