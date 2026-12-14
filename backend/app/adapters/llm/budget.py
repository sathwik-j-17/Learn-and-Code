"""Hard daily token cap shared by every LLM call, so free tiers are never overrun.

The count lives in a ledger (Mongo in production) keyed by the UTC day, so a Render
restart or cold start does not reset it. A cap of 0 disables the check.
"""

import asyncio
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from typing import Protocol

from app.domain.errors import LlmBudgetExceededError


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class TokenLedger(Protocol):
    async def used(self, day: str) -> int:
        ...

    async def add(self, day: str, tokens: int) -> None:
        ...


class InMemoryTokenLedger:
    def __init__(self) -> None:
        self._days: dict[str, int] = {}

    async def used(self, day: str) -> int:
        return self._days.get(day, 0)

    async def add(self, day: str, tokens: int) -> None:
        self._days[day] = self._days.get(day, 0) + tokens


class DailyTokenBudget:
    """Refuses a call when used + estimate would pass the cap (overrun is at most one
    call's estimation error). Actual usage is recorded after each successful call."""

    def __init__(
        self,
        cap: int,
        ledger: TokenLedger | None = None,
        clock: Callable[[], datetime] = _utc_now,
    ) -> None:
        self.cap = cap
        self._ledger = ledger or InMemoryTokenLedger()
        self._clock = clock
        self._lock = asyncio.Lock()

    def _day(self) -> str:
        return self._clock().strftime("%Y-%m-%d")

    def resets_at(self) -> datetime:
        now = self._clock()
        return (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)

    async def reserve(self, estimate: int) -> None:
        if self.cap <= 0:
            return
        async with self._lock:
            used = await self._ledger.used(self._day())
        if used + max(0, estimate) > self.cap:
            raise LlmBudgetExceededError(self.resets_at(), used=used, cap=self.cap)

    async def record(self, tokens: int) -> None:
        if tokens <= 0:
            return
        async with self._lock:
            await self._ledger.add(self._day(), tokens)

    async def snapshot(self) -> dict:
        return {
            "day": self._day(),
            "used": await self._ledger.used(self._day()),
            "cap": self.cap,
            "resets_at": self.resets_at().isoformat(),
        }
