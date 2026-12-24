"""Hard daily token cap shared by every LLM call, so free tiers are never overrun.

The count lives in a ledger (Mongo in production) keyed by the UTC day, so a Render
restart or cold start does not reset it. A cap of 0 disables the check.
Reservations are atomic: used tokens increase before the provider is called and
the unused estimate is released afterwards.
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

    async def try_reserve(self, day: str, estimate: int, cap: int) -> bool:
        ...


class InMemoryTokenLedger:
    def __init__(self) -> None:
        self._days: dict[str, int] = {}
        self._lock = asyncio.Lock()

    async def used(self, day: str) -> int:
        return self._days.get(day, 0)

    async def add(self, day: str, tokens: int) -> None:
        async with self._lock:
            self._days[day] = max(0, self._days.get(day, 0) + tokens)

    async def try_reserve(self, day: str, estimate: int, cap: int) -> bool:
        async with self._lock:
            used = self._days.get(day, 0)
            if used + max(0, estimate) > cap:
                return False
            self._days[day] = used + max(0, estimate)
            return True


class DailyTokenBudget:
    """Atomically reserves an estimate against the daily cap, then settles to actual usage."""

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
        estimate = max(0, estimate)
        reserved = await self._ledger.try_reserve(self._day(), estimate, self.cap)
        if not reserved:
            used = await self._ledger.used(self._day())
            raise LlmBudgetExceededError(self.resets_at(), used=used, cap=self.cap)

    async def settle(self, reserved: int, actual: int) -> None:
        """Replace a prior reservation with the tokens actually spent."""
        if self.cap <= 0:
            return
        delta = actual - max(0, reserved)
        if delta:
            await self._ledger.add(self._day(), delta)

    async def record(self, tokens: int) -> None:
        """Back-compat: add tokens with no prior reservation."""
        if tokens <= 0 or self.cap <= 0:
            return
        await self._ledger.add(self._day(), tokens)

    async def snapshot(self) -> dict:
        return {
            "day": self._day(),
            "used": await self._ledger.used(self._day()),
            "cap": self.cap,
            "resets_at": self.resets_at().isoformat(),
        }
