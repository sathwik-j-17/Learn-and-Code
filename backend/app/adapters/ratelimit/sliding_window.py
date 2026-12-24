"""In-process sliding-window rate limiter (per client key).

Good enough for a single API instance. With several replicas, move this to Redis
(same interface) — see docs/features/v7-scaling-platform.md.
"""

import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass


@dataclass
class RateLimitDecision:
    allowed: bool
    retry_after_seconds: int = 0


class SlidingWindowRateLimiter:
    def __init__(
        self,
        limits: list[tuple[int, float]],
        clock: Callable[[], float] = time.monotonic,
        max_keys: int = 10_000,
    ) -> None:
        """``limits`` is a list of (max_requests, window_seconds), e.g. [(5, 60), (50, 86400)].

        A limit of 0 requests disables that window.
        """
        self._limits = [(n, w) for n, w in limits if n > 0]
        self._clock = clock
        self._max_keys = max_keys
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def hit(self, key: str) -> RateLimitDecision:
        """Record one request for ``key`` if every window allows it."""
        if not self._limits:
            return RateLimitDecision(allowed=True)
        now = self._clock()
        longest = max(w for _, w in self._limits)
        with self._lock:
            hits = self._hits.setdefault(key, deque())
            while hits and now - hits[0] >= longest:
                hits.popleft()
            retry_after = 0.0
            for max_requests, window in self._limits:
                in_window = [t for t in hits if now - t < window]
                if len(in_window) >= max_requests:
                    retry_after = max(retry_after, window - (now - in_window[0]))
            if retry_after > 0:
                return RateLimitDecision(allowed=False, retry_after_seconds=int(retry_after) + 1)
            hits.append(now)
            if len(self._hits) > self._max_keys:
                self._evict(now, longest)
            return RateLimitDecision(allowed=True)

    def _evict(self, now: float, longest: float) -> None:
        stale = [k for k, v in self._hits.items() if not v or now - v[-1] >= longest]
        for k in stale:
            del self._hits[k]
        if len(self._hits) <= self._max_keys:
            return
        overflow = len(self._hits) - self._max_keys
        oldest = sorted(self._hits.items(), key=lambda kv: kv[1][-1] if kv[1] else 0.0)
        for key, _ in oldest[:overflow]:
            del self._hits[key]
