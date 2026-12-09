import json
import logging
import re
import time
from collections.abc import Sequence
from typing import Any

import httpx

from app.adapters.llm.prompts import PROMPT_VERSION, SYSTEM_PROMPT, build_user_prompt, item_text
from app.adapters.llm.usage import UsageTracker, estimate_cost
from app.domain.entities import (
    ChatMessage,
    ChatReply,
    CollectedItem,
    ExplanationResult,
    LlmUsage,
    RawItemRecord,
)
from app.domain.enums import Category

logger = logging.getLogger(__name__)

_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.MULTILINE)


class OpenAICompatibleLlmClient:
    """Any OpenAI-compatible ``/chat/completions`` endpoint.

    Used for the Hugging Face Inference Providers router (default,
    ``google/gemma-3-4b-it``), Groq (fallback, ``openai/gpt-oss-20b``) and any other
    compatible endpoint. Records token usage and estimated cost per call.
    """

    def __init__(
        self,
        *,
        name: str,
        base_url: str,
        api_key: str,
        model: str,
        price_input_per_m: float = 0.0,
        price_output_per_m: float = 0.0,
        timeout_seconds: float = 60.0,
        summary_max_tokens: int = 1200,
        chat_max_tokens: int = 600,
        usage: UsageTracker | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.name = name
        self.model = model
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._price_in = price_input_per_m
        self._price_out = price_output_per_m
        self._timeout = timeout_seconds
        self._summary_max_tokens = summary_max_tokens
        self._chat_max_tokens = chat_max_tokens
        self._usage = usage or UsageTracker()
        self._transport = transport

    @classmethod
    def from_settings(cls, settings, usage: UsageTracker | None = None):  # noqa: ANN001, ANN206
        """Generic ``LLM_BASE_URL`` / ``LLM_API_KEY`` / ``LLM_MODEL`` endpoint."""
        return cls(
            name="openai_compatible",
            base_url=settings.llm_base_url,
            api_key=settings.llm_api_key,
            model=settings.llm_model,
            price_input_per_m=settings.llm_price_input_per_m,
            price_output_per_m=settings.llm_price_output_per_m,
            timeout_seconds=settings.llm_timeout_seconds,
            summary_max_tokens=settings.llm_summary_max_tokens,
            chat_max_tokens=settings.llm_chat_max_tokens,
            usage=usage,
        )

    async def explain(self, item: CollectedItem | RawItemRecord) -> ExplanationResult:
        payload: dict[str, Any] = {
            "model": self.model,
            "temperature": 0.2,
            "max_tokens": self._summary_max_tokens,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": build_user_prompt(
                        item.title, item.url, item.source_name, item_text(item)
                    ),
                },
            ],
        }
        content, usage = await self._complete(payload, operation="summary")
        parsed = parse_json_object(content)
        result = self._to_result(parsed, model=self.model)
        result.usage = usage
        return result

    async def chat(self, system_prompt: str, messages: Sequence[ChatMessage]) -> ChatReply:
        payload: dict[str, Any] = {
            "model": self.model,
            "temperature": 0.2,
            "max_tokens": self._chat_max_tokens,
            "messages": [{"role": "system", "content": system_prompt}]
            + [{"role": m.role, "content": m.content} for m in messages],
        }
        content, usage = await self._complete(payload, operation="chat")
        return ChatReply(content=content.strip(), model=self.model, usage=usage)

    async def _complete(self, payload: dict[str, Any], operation: str) -> tuple[str, LlmUsage]:
        if not self._api_key:
            raise RuntimeError(f"No API key configured for LLM provider {self.name}")
        if self.model.startswith("openai/gpt-oss"):
            # Reasoning models: keep hidden reasoning short so answers stay cheap and fast.
            payload["reasoning_effort"] = "low"
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        started = time.perf_counter()
        usage = LlmUsage(provider=self.name, model=self.model, operation=operation)
        try:
            async with httpx.AsyncClient(
                timeout=self._timeout, transport=self._transport
            ) as client:
                response = await client.post(
                    f"{self._base_url}/chat/completions", headers=headers, json=payload
                )
                response.raise_for_status()
                data = response.json()
            content = data["choices"][0]["message"].get("content") or ""
            if not content.strip():
                raise ValueError("LLM returned an empty message")
        except Exception as exc:
            usage.latency_ms = int((time.perf_counter() - started) * 1000)
            self._usage.record(usage, ok=False, error=_safe_error(exc))
            raise
        tokens = data.get("usage") or {}
        usage.input_tokens = int(tokens.get("prompt_tokens") or 0)
        usage.output_tokens = int(tokens.get("completion_tokens") or 0)
        usage.cost_usd = estimate_cost(
            usage.input_tokens, usage.output_tokens, self._price_in, self._price_out
        )
        usage.latency_ms = int((time.perf_counter() - started) * 1000)
        self._usage.record(usage, ok=True)
        return content, usage

    def _to_result(self, parsed: dict[str, Any], model: str) -> ExplanationResult:
        category_raw = str(parsed.get("category", "Other"))
        try:
            category = Category(category_raw)
        except ValueError:
            category = Category.OTHER

        try:
            relevance = float(parsed.get("relevance_score", 0.5))
        except (TypeError, ValueError):
            relevance = 0.5
        relevance = max(0.0, min(1.0, relevance))

        return ExplanationResult(
            title=str(parsed.get("title", "")).strip() or "Untitled",
            summary_30s=str(parsed.get("summary_30s", "")).strip(),
            problem=str(parsed.get("problem", "")).strip(),
            how_it_works=str(parsed.get("how_it_works", "")).strip(),
            why_it_matters=str(parsed.get("why_it_matters", "")).strip(),
            who_should_care=str(parsed.get("who_should_care", "")).strip(),
            category=category,
            deep_dive=str(parsed.get("deep_dive", "")).strip(),
            uncertainty_notes=str(parsed.get("uncertainty_notes", "")).strip(),
            relevance_score=relevance,
            model=model,
            prompt_version=PROMPT_VERSION,
        )


def parse_json_object(content: str) -> dict[str, Any]:
    """Parse a JSON object even if the model wrapped it in a code fence or prose."""
    text = _FENCE.sub("", content.strip())
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start == -1 or end <= start:
            raise
        parsed = json.loads(text[start : end + 1])
    if not isinstance(parsed, dict):
        raise ValueError("LLM did not return a JSON object")
    if not str(parsed.get("summary_30s", "")).strip():
        raise ValueError("LLM JSON is missing summary_30s")
    return parsed


def _safe_error(exc: Exception) -> str:
    """Error text for logs: status code / type only, never request headers."""
    if isinstance(exc, httpx.HTTPStatusError):
        return f"HTTP {exc.response.status_code}"
    return f"{type(exc).__name__}: {str(exc)[:200]}"
