"""Errors shared across layers."""


class LlmRateLimitedError(RuntimeError):
    """The LLM provider answered 429 (rate limit) and retrying did not help in time.

    Transient: the same request normally succeeds a few seconds later. `retry_after` is the
    provider's hint in seconds, when it gave one.
    """

    def __init__(self, message: str, retry_after: float | None = None) -> None:
        super().__init__(message)
        self.retry_after = retry_after


class LlmBudgetExceededError(RuntimeError):
    """The app's own daily LLM token cap (LLM_DAILY_TOKEN_CAP) is used up until resets_at."""

    def __init__(self, resets_at, used: int = 0, cap: int = 0) -> None:  # noqa: ANN001
        super().__init__(f"daily LLM token cap reached ({used}/{cap})")
        self.resets_at = resets_at
        self.used = used
        self.cap = cap


def find_rate_limit(exc: BaseException | None) -> LlmRateLimitedError | None:
    """Return the rate-limit error in `exc`'s cause chain, if any (fallbacks wrap errors)."""
    seen: set[int] = set()
    while exc is not None and id(exc) not in seen:
        if isinstance(exc, LlmRateLimitedError):
            return exc
        seen.add(id(exc))
        exc = exc.__cause__ or exc.__context__
    return None


class EmbeddingError(RuntimeError):
    """The embedding provider failed or its daily cap is used up. Search falls back to keywords."""


class QuotaExceededError(RuntimeError):
    """A metered free-tier API (Tavily, Semantic Scholar) has used its allowance for the period."""

    def __init__(self, name: str, used: int, cap: int) -> None:
        super().__init__(f"{name} allowance used up ({used} of {cap})")
        self.name = name
        self.used = used
        self.cap = cap


class DuplicateItemError(RuntimeError):
    """Insert lost a unique-index race (same content hash or canonical URL)."""
