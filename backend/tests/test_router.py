from datetime import datetime, timezone

import pytest

from app.adapters.llm import DailyTokenBudget, InMemoryTokenLedger, build_llm_client
from app.domain.entities import ChatMessage
from app.domain.errors import LlmBudgetExceededError
from tests.conftest import IsolatedSettings

MSG = [ChatMessage(role="user", content="What is RAG?")]


async def test_daily_cap_blocks_before_calling_gateway():
    client = build_llm_client(
        IsolatedSettings(
            ai_gateway_base_url="https://test.example",
            ai_gateway_api_key="x",
            llm_daily_token_cap=10,
        )
    )
    with pytest.raises(LlmBudgetExceededError):
        await client.chat("sys", MSG)


async def test_cap_resets_on_a_new_utc_day_and_zero_disables():
    ledger = InMemoryTokenLedger()
    await ledger.add("2026-12-13", 10_000)
    budget = DailyTokenBudget(
        cap=1000, ledger=ledger, clock=lambda: datetime(2026, 12, 14, tzinfo=timezone.utc)
    )
    await budget.reserve(500)  # yesterday's usage does not count
    await DailyTokenBudget(cap=0, ledger=ledger).reserve(10**9)
