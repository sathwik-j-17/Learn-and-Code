"""Errors shared across layers."""


class LlmRateLimitedError(RuntimeError):
    """The LLM provider answered 429 (rate limit) and retrying did not help in time.

    Transient: the same request normally succeeds a few seconds later. `retry_after` is the
    provider's hint in seconds, when it gave one.
    """

    def __init__(self, message: str, retry_after: float | None = None) -> None:
        super().__init__(message)
        self.retry_after = retry_after


def find_rate_limit(exc: BaseException | None) -> LlmRateLimitedError | None:
    """Return the rate-limit error in `exc`'s cause chain, if any (fallbacks wrap errors)."""
    seen: set[int] = set()
    while exc is not None and id(exc) not in seen:
        if isinstance(exc, LlmRateLimitedError):
            return exc
        seen.add(id(exc))
        exc = exc.__cause__ or exc.__context__
    return None
