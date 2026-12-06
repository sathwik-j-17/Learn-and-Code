from dataclasses import dataclass, field


@dataclass
class SourceRunResult:
    source_name: str
    collected: int = 0
    created: int = 0
    duplicates: int = 0
    explained: int = 0
    failed: int = 0
    errors: list[str] = field(default_factory=list)


@dataclass
class PipelineRunResult:
    sources: list[SourceRunResult] = field(default_factory=list)
    total_explained: int = 0

    @property
    def ok(self) -> bool:
        return all(not s.errors for s in self.sources)


@dataclass
class FeedQuery:
    limit: int = 20
    category: str | None = None
