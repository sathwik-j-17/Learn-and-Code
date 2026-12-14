"""Monthly or daily allowance for a metered free-tier API (Tavily, Semantic Scholar).

The count lives in the same small ledger the LLM token cap uses, so it survives restarts
and works across instances. A request is counted *before* it is sent (a failed request still
counts), so the app can only ever under-spend the free tier, never over-spend it.
"""

import asyncio
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Protocol

from app.domain.errors import QuotaExceededError


class UsageLedger(Protocol):
    async def used(self, day: str) -> int: ...

    async def add(self, day: str, tokens: int) -> None: ...


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Allowance:
    """``cap`` requests per ``period`` ("month" or "day"), counted in UTC. A cap of 0 turns
    the metered API off."""

    def __init__(
        self,
        ledger: UsageLedger,
        name: str,
        cap: int,
        period: str = "month",
        clock: Callable[[], datetime] = _utc_now,
    ) -> None:
        if period not in {"month", "day"}:
            raise ValueError("period must be 'month' or 'day'")
        self._ledger = ledger
        self.name = name
        self.cap = max(0, cap)
        self.period = period
        self._clock = clock
        self._lock = asyncio.Lock()

    def _key(self) -> str:
        now = self._clock()
        stamp = now.strftime("%Y-%m") if self.period == "month" else now.strftime("%Y-%m-%d")
        return f"{self.name}:{stamp}"

    async def used(self) -> int:
        return await self._ledger.used(self._key())

    async def take(self, amount: int = 1) -> int:
        """Count ``amount`` requests, or raise QuotaExceededError when the cap would be passed.
        Returns how many have been used after this one."""
        async with self._lock:
            used = await self._ledger.used(self._key())
            if used + amount > self.cap:
                raise QuotaExceededError(self.name, used, self.cap)
            await self._ledger.add(self._key(), amount)
            return used + amount
