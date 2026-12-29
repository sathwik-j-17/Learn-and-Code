"""Task-specific Langfuse routes sharing a single application usage budget."""

from collections.abc import Sequence
from urllib.parse import urlsplit

from app.adapters.llm.budget import DailyTokenBudget, TokenLedger
from app.adapters.llm.openai_compatible import OpenAICompatibleLlmClient
from app.adapters.llm.prompts import item_text
from app.adapters.llm.usage import UsageTracker
from app.core.settings import Settings
from app.domain.entities import (
    ChatMessage,
    ChatReply,
    CollectedItem,
    ExplanationResult,
    RawItemRecord,
)


class GatewayClient:
    name = "langfuse"

    def __init__(
        self, settings: Settings, usage: UsageTracker, budget: DailyTokenBudget, task: str = "chat"
    ) -> None:
        self.settings = settings
        self.usage = usage
        self.budget = budget
        self.model = getattr(settings, f"ai_{task}_model")
        self.client = OpenAICompatibleLlmClient(
            name=self.name,
            base_url=settings.ai_gateway_base_url,
            api_key=settings.ai_gateway_api_key,
            model=self.model,
            timeout_seconds=settings.llm_timeout_seconds,
            summary_max_tokens=settings.llm_summary_max_tokens,
            chat_max_tokens=settings.llm_chat_max_tokens,
            max_retries=settings.llm_max_retries,
            retry_max_wait_seconds=settings.llm_retry_max_wait_seconds,
            usage=usage,
        )

    def for_task(self, task: str) -> "GatewayClient":
        return GatewayClient(self.settings, self.usage, self.budget, task)

    async def explain(self, item: CollectedItem | RawItemRecord) -> ExplanationResult:
        estimate = (len(item_text(item)) + 3000) // 4 + self.settings.llm_summary_max_tokens
        await self.budget.reserve(estimate)
        result = await self.for_task("summary").client.explain(item)
        if result.usage:
            await self.budget.record(result.usage.input_tokens + result.usage.output_tokens)
        return result

    async def chat(self, system_prompt: str, messages: Sequence[ChatMessage]) -> ChatReply:
        chars = len(system_prompt) + sum(len(m.content) for m in messages)
        await self.budget.reserve(chars // 4 + self.settings.llm_chat_max_tokens)
        result = await self.client.chat(system_prompt, messages)
        if result.usage:
            await self.budget.record(result.usage.input_tokens + result.usage.output_tokens)
        return result


def build_llm_client(
    settings: Settings, usage: UsageTracker | None = None, ledger: TokenLedger | None = None
) -> GatewayClient:
    url = urlsplit(settings.ai_gateway_base_url)
    if (
        url.scheme != "https"
        or not url.hostname
        or url.username
        or url.query
        or url.fragment
        or not settings.ai_gateway_api_key.strip()
    ):
        raise ValueError("Configure HTTPS AI_GATEWAY_BASE_URL and AI_GATEWAY_API_KEY")
    for task in ("chat", "summary", "memory", "deep_dive", "concept"):
        if not getattr(settings, f"ai_{task}_model").strip():
            raise ValueError(f"Missing AI_{task.upper()}_MODEL")
    return GatewayClient(
        settings, usage or UsageTracker(), DailyTokenBudget(settings.llm_daily_token_cap, ledger)
    )
