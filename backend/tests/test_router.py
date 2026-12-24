import asyncio
from datetime import datetime, timezone

import pytest

from app.adapters.llm import DailyTokenBudget, InMemoryTokenLedger, LlmRouter, build_llm_client
from app.core.settings import Settings
from app.domain.entities import ChatMessage, ChatReply, LlmUsage
from app.domain.errors import LlmBudgetExceededError, LlmRateLimitedError

MSG = [ChatMessage(role="user", content="What is RAG?")]


class FakeClient:
    def __init__(self, name: str, fail: Exception | None = None, tokens: int = 100) -> None:
        self.name = name
        self.model = f"{name}-model"
        self.fail = fail
        self.tokens = tokens
        self.calls = 0

    async def chat(self, system_prompt, messages):  # noqa: ANN001, ANN201
        self.calls += 1
        if self.fail:
            raise self.fail
        usage = LlmUsage(self.name, self.model, "chat", input_tokens=self.tokens, output_tokens=0)
        return ChatReply(content=f"answer from {self.name}", model=self.model, usage=usage)

    async def explain(self, item):  # noqa: ANN001, ANN201
        raise NotImplementedError


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


async def test_falls_back_to_next_provider():
    first = FakeClient("groq", fail=RuntimeError("boom"))
    second = FakeClient("gemini")
    reply = await LlmRouter([first, second]).chat("sys", MSG)
    assert reply.content == "answer from gemini"
    assert first.calls == 1 and second.calls == 1


async def test_rate_limited_provider_is_skipped_until_cooldown_ends():
    clock = Clock()
    limited = FakeClient("groq", fail=LlmRateLimitedError("tpm", retry_after=20))
    backup = FakeClient("openrouter")
    router = LlmRouter([limited, backup], clock=clock)
    await router.chat("sys", MSG)
    await router.chat("sys", MSG)
    assert limited.calls == 1  # second request went straight to the backup
    assert router.cooling_down() == ["groq:groq-model"]
    clock.now += 21
    await router.chat("sys", MSG)
    assert limited.calls == 2


async def test_all_cooling_down_raises_rate_limited():
    clock = Clock()
    only = FakeClient("groq", fail=LlmRateLimitedError("tpm", retry_after=30))
    router = LlmRouter([only], clock=clock)
    with pytest.raises(RuntimeError):
        await router.chat("sys", MSG)
    with pytest.raises(LlmRateLimitedError):
        await router.chat("sys", MSG)


async def test_daily_cap_blocks_before_calling_any_provider():
    day = datetime(2026, 12, 14, 10, tzinfo=timezone.utc)
    budget = DailyTokenBudget(cap=1000, ledger=InMemoryTokenLedger(), clock=lambda: day)
    client = FakeClient("groq", tokens=950)
    router = LlmRouter([client], budget=budget, chat_output_tokens=100)
    await router.chat("sys", MSG)
    assert (await budget.snapshot())["used"] == 950
    with pytest.raises(LlmBudgetExceededError) as info:
        await router.chat("sys", MSG)
    assert client.calls == 1
    assert info.value.resets_at == datetime(2026, 12, 15, tzinfo=timezone.utc)


async def test_cap_resets_on_a_new_utc_day_and_zero_disables():
    ledger = InMemoryTokenLedger()
    await ledger.add("2026-12-13", 10_000)
    budget = DailyTokenBudget(
        cap=1000, ledger=ledger, clock=lambda: datetime(2026, 12, 14, tzinfo=timezone.utc)
    )
    await budget.reserve(500)  # yesterday's usage does not count
    await DailyTokenBudget(cap=0, ledger=ledger).reserve(10**9)


async def test_concurrent_reserves_cannot_overshoot_the_cap():
    budget = DailyTokenBudget(cap=100, ledger=InMemoryTokenLedger())

    async def one():
        try:
            await budget.reserve(60)
            return True
        except LlmBudgetExceededError:
            return False

    first, second = await asyncio.gather(one(), one())
    assert sorted([first, second]) == [False, True]
    assert (await budget.snapshot())["used"] == 60
    await budget.settle(60, 10)
    assert (await budget.snapshot())["used"] == 10


def test_factory_adds_optional_fallbacks_only_when_keys_exist():
    base = dict(use_mock_llm=False, llm_provider="groq", groq_api_key="gsk_x")
    plain = build_llm_client(Settings(**base, llm_fallback_provider="none"))
    assert isinstance(plain, LlmRouter)
    assert plain.chain == ["groq:openai/gpt-oss-20b"]
    full = build_llm_client(
        Settings(
            **base,
            llm_fallback_provider="none",
            groq_fallback_models="openai/gpt-oss-120b",
            gemini_api_key="g",
            openrouter_api_key="o",
            llm_daily_token_cap=1234,
        )
    )
    assert full.chain == [
        "groq:openai/gpt-oss-20b",
        "groq:openai/gpt-oss-120b",
        "gemini:gemini-2.5-flash-lite",
        "openrouter:openai/gpt-oss-20b:free",
    ]
    assert full.budget.cap == 1234
