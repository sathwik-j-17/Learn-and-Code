"""LLM router: ordered fallback chain on free providers, with a hard daily token cap and a
cool-down for providers that just answered 429 (so we skip them instead of waiting)."""

import logging
import time
from collections.abc import Awaitable, Callable, Sequence
from typing import Any

from app.adapters.llm.budget import DailyTokenBudget
from app.adapters.llm.prompts import item_text
from app.domain.entities import (
    ChatMessage,
    ChatReply,
    CollectedItem,
    ExplanationResult,
    RawItemRecord,
)
from app.domain.errors import LlmBudgetExceededError, LlmRateLimitedError, find_rate_limit
from app.domain.ports import LlmClient

logger = logging.getLogger(__name__)

CHARS_PER_TOKEN = 4
MAX_COOLDOWN_SECONDS = 600.0


class LlmRouter:
    """Try providers in order; first success wins.

    * Budget: every call reserves an estimate (prompt chars / 4 + output cap) against the
      daily cap before any provider is called; the real usage is recorded afterwards.
    * Cool-down: a provider that fails with a rate limit is skipped until its Retry-After
      passes (default 30 s), so the next request goes straight to the next provider.
    """

    def __init__(
        self,
        clients: Sequence[LlmClient],
        budget: DailyTokenBudget | None = None,
        summary_output_tokens: int = 1000,
        chat_output_tokens: int = 700,
        default_cooldown_seconds: float = 30.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if not clients:
            raise ValueError("LlmRouter needs at least one client")
        self._clients = list(clients)
        self.name = getattr(self._clients[0], "name", "llm")
        self.model = getattr(self._clients[0], "model", "")
        self.budget = budget
        self._summary_out = summary_output_tokens
        self._chat_out = chat_output_tokens
        self._default_cooldown = default_cooldown_seconds
        self._clock = clock
        self._cooldown_until: dict[int, float] = {}

    @property
    def chain(self) -> list[str]:
        return [f"{getattr(c, 'name', '?')}:{getattr(c, 'model', '?')}" for c in self._clients]

    async def explain(self, item: CollectedItem | RawItemRecord) -> ExplanationResult:
        estimate = (len(item_text(item)) + 3000) // CHARS_PER_TOKEN + self._summary_out
        return await self._route("summary", lambda c: c.explain(item), estimate)

    async def chat(self, system_prompt: str, messages: Sequence[ChatMessage]) -> ChatReply:
        chars = len(system_prompt) + sum(len(m.content) for m in messages)
        estimate = chars // CHARS_PER_TOKEN + self._chat_out
        return await self._route("chat", lambda c: c.chat(system_prompt, messages), estimate)

    def cooling_down(self) -> list[str]:
        now = self._clock()
        return [
            f"{getattr(c, 'name', '?')}:{getattr(c, 'model', '?')}"
            for i, c in enumerate(self._clients)
            if self._cooldown_until.get(i, 0) > now
        ]

    async def _route(
        self, op: str, call: Callable[[Any], Awaitable[Any]], estimate: int
    ) -> Any:  # noqa: ANN401
        reserved = 0
        if self.budget is not None:
            await self.budget.reserve(estimate)
            reserved = max(0, estimate)
        last: Exception | None = None
        now = self._clock()
        try:
            for index, client in enumerate(self._clients):
                label = f"{getattr(client, 'name', '?')}:{getattr(client, 'model', '?')}"
                if self._cooldown_until.get(index, 0) > now:
                    logger.info("llm_router op=%s skip=%s reason=cooldown", op, label)
                    continue
                try:
                    result = await call(client)
                except LlmBudgetExceededError:
                    raise
                except Exception as exc:  # noqa: BLE001
                    last = exc
                    limited = find_rate_limit(exc)
                    if limited is not None:
                        wait = limited.retry_after or self._default_cooldown
                        self._cooldown_until[index] = self._clock() + min(
                            max(wait, 1.0), MAX_COOLDOWN_SECONDS
                        )
                    logger.warning(
                        "llm_router op=%s provider=%s failed: %s", op, label, type(exc).__name__
                    )
                    continue
                usage = getattr(result, "usage", None)
                actual = (
                    usage.input_tokens + usage.output_tokens if usage is not None else reserved
                )
                if self.budget is not None:
                    await self.budget.settle(reserved, actual)
                    reserved = 0
                return result
            if self.budget is not None and reserved:
                await self.budget.settle(reserved, 0)
                reserved = 0
            if last is None:
                waits = [t - now for t in self._cooldown_until.values() if t > now]
                raise LlmRateLimitedError(
                    "every LLM provider is cooling down", retry_after=min(waits) if waits else None
                )
            labels = ", ".join(
                f"{getattr(c, 'name', '?')}:{getattr(c, 'model', '?')}" for c in self._clients
            )
            raise RuntimeError(f"All LLM providers failed ({labels})") from last
        except Exception:
            if self.budget is not None and reserved:
                await self.budget.settle(reserved, 0)
            raise
