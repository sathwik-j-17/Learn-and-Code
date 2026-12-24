import asyncio
import json
import logging
import re
import time
from collections.abc import Awaitable, Callable, Sequence
from typing import Any

import httpx

from app.adapters.llm.prompts import PROMPT_VERSION, build_summary_prompt, item_text
from app.adapters.llm.specs import TaskParams
from app.adapters.llm.usage import UsageTracker, estimate_cost
from app.domain.card import known_facts
from app.domain.entities import (
    ChatMessage,
    ChatReply,
    CollectedItem,
    ExplanationResult,
    LlmUsage,
    RawItemRecord,
)
from app.domain.enums import Category, ItemKind, kind_for
from app.domain.errors import LlmRateLimitedError

logger = logging.getLogger(__name__)

_TRY_AGAIN = re.compile(r"try again in\s+(?:(\d+)m)?\s*(\d+(?:\.\d+)?)\s*(ms|s)", re.IGNORECASE)
_RETRYABLE_STATUS = {429, 503}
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
        max_retries: int = 2,
        retry_max_wait_seconds: float = 15.0,
        usage: UsageTracker | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        send_reasoning_effort: bool = True,
        summary_params: TaskParams | None = None,
        chat_params: TaskParams | None = None,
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
        self._max_retries = max_retries
        self._retry_max_wait = retry_max_wait_seconds
        self._sleep = sleep
        self._usage = usage or UsageTracker()
        self._transport = transport
        self._send_reasoning_effort = send_reasoning_effort
        self._summary_params = summary_params or TaskParams(
            temperature=0.2, max_tokens=summary_max_tokens, json_object=True
        )
        self._chat_params = chat_params or TaskParams(
            temperature=0.4, max_tokens=chat_max_tokens, json_object=False
        )
        self._client: httpx.AsyncClient | None = None

    def _http(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(timeout=self._timeout, transport=self._transport)
        return self._client

    async def aclose(self) -> None:
        if self._client is not None and not self._client.is_closed:
            await self._client.aclose()
            self._client = None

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
            max_retries=settings.llm_max_retries,
            retry_max_wait_seconds=settings.llm_retry_max_wait_seconds,
            usage=usage,
        )

    async def explain(self, item: CollectedItem | RawItemRecord) -> ExplanationResult:
        kind = kind_for(item.source_type)
        prompt = build_summary_prompt(
            item.title,
            item.url,
            item.source_name,
            item_text(item),
            kind=kind,
            known=known_facts(item, kind),  # type: ignore[arg-type]
        )
        payload: dict[str, Any] = {
            "model": self.model,
            "temperature": self._summary_params.temperature,
            "max_tokens": self._summary_params.max_tokens,
            **(
                {"response_format": {"type": "json_object"}}
                if self._summary_params.json_object
                else {}
            ),
            "messages": [
                {"role": "system", "content": prompt.system},
                {"role": "user", "content": prompt.user},
            ],
        }
        content, usage = await self._complete(payload, operation="summary")
        parsed = parse_json_object(content)
        result = self._to_result(parsed, model=self.model, kind=kind, title=item.title)
        result.usage = usage
        return result

    async def chat(self, system_prompt: str, messages: Sequence[ChatMessage]) -> ChatReply:
        payload: dict[str, Any] = {
            "model": self.model,
            "temperature": self._chat_params.temperature,
            "max_tokens": self._chat_params.max_tokens,
            "messages": [{"role": "system", "content": system_prompt}]
            + [{"role": m.role, "content": m.content} for m in messages],
        }
        content, usage = await self._complete(payload, operation="chat")
        return ChatReply(content=content.strip(), model=self.model, usage=usage)

    async def _complete(self, payload: dict[str, Any], operation: str) -> tuple[str, LlmUsage]:
        if not self._api_key:
            raise RuntimeError(f"No API key configured for LLM provider {self.name}")
        if self._send_reasoning_effort and self.model.startswith("openai/gpt-oss"):
            # Reasoning models: keep hidden reasoning short so answers stay cheap and fast.
            payload["reasoning_effort"] = "low"
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        started = time.perf_counter()
        usage = LlmUsage(provider=self.name, model=self.model, operation=operation)
        attempt = 0
        while True:
            try:
                response = await self._http().post(
                    f"{self._base_url}/chat/completions", headers=headers, json=payload
                )
                response.raise_for_status()
                data = response.json()
                content = data["choices"][0]["message"].get("content") or ""
                if not content.strip():
                    raise ValueError("LLM returned an empty message")
                break
            except Exception as exc:
                usage.latency_ms = int((time.perf_counter() - started) * 1000)
                self._usage.record(usage, ok=False, error=_safe_error(exc))
                if not (
                    isinstance(exc, httpx.HTTPStatusError)
                    and exc.response.status_code in _RETRYABLE_STATUS
                ):
                    raise
                retry_after = _retry_after_seconds(exc.response)
                detail = _provider_message(exc.response)
                logger.warning(
                    "llm_rate_limited provider=%s model=%s status=%s attempt=%d "
                    "retry_after=%s detail=%s",
                    self.name,
                    self.model,
                    exc.response.status_code,
                    attempt + 1,
                    retry_after,
                    detail,
                )
                wait = retry_after if retry_after is not None else 2.0 * (attempt + 1)
                if attempt >= self._max_retries or wait > self._retry_max_wait:
                    if exc.response.status_code == 429:
                        raise LlmRateLimitedError(detail or "rate limited", retry_after) from exc
                    raise
                attempt += 1
                await self._sleep(wait + 0.25)
        tokens = data.get("usage") or {}
        usage.input_tokens = int(tokens.get("prompt_tokens") or 0)
        usage.output_tokens = int(tokens.get("completion_tokens") or 0)
        usage.cost_usd = estimate_cost(
            usage.input_tokens, usage.output_tokens, self._price_in, self._price_out
        )
        usage.latency_ms = int((time.perf_counter() - started) * 1000)
        self._usage.record(usage, ok=True)
        return content, usage

    def _to_result(
        self,
        parsed: dict[str, Any],
        model: str,
        kind: ItemKind = ItemKind.NEWS,
        title: str = "",
    ) -> ExplanationResult:
        category_raw = str(parsed.get("category") or _CATEGORY_BY_KIND[kind])
        try:
            category = Category(category_raw)
        except ValueError:
            category = Category.OTHER

        try:
            relevance = float(parsed.get("relevance_score", 0.5))
        except (TypeError, ValueError):
            relevance = 0.5
        relevance = max(0.0, min(1.0, relevance))

        level = str(parsed.get("level", "")).strip().lower()
        return ExplanationResult(
            title=str(parsed.get("title", "")).strip() or title or "Untitled",
            summary_30s=_tldr(parsed),
            problem=str(parsed.get("problem", "")).strip(),
            how_it_works=str(parsed.get("how_it_works", "")).strip(),
            why_it_matters=str(parsed.get("why_it_matters", "")).strip(),
            who_should_care=str(parsed.get("who_should_care", "")).strip(),
            category=category,
            deep_dive=str(parsed.get("deep_dive", "")).strip(),
            uncertainty_notes=str(
                parsed.get("not_stated", parsed.get("uncertainty_notes", ""))
            ).strip(),
            relevance_score=relevance,
            model=model,
            prompt_version=PROMPT_VERSION,
            kind=kind.value,
            key_points=_string_list(parsed.get("key_points"), limit=5),
            use_it_if=str(parsed.get("use_it_if", "")).strip(),
            facts=_facts(parsed.get("facts")),
            level=level if level in _LEVELS else "",
            tags=[t.lower() for t in _string_list(parsed.get("tags"), limit=3)],
        )


def parse_json_object(content: str) -> dict[str, Any]:
    """Parse a JSON object even if the model wrapped it in a code fence or prose."""
    text = _FENCE.sub("", content.strip())
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        parsed = _first_json_object(text)
    if not isinstance(parsed, dict):
        raise ValueError("LLM did not return a JSON object")
    if not _tldr(parsed):
        points = parsed.get("key_points")
        fallback = ""
        if isinstance(points, list) and points:
            fallback = str(points[0]).strip()
        if not fallback:
            raise ValueError("LLM JSON is missing tldr")
        parsed["tldr"] = fallback
    return parsed


def _first_json_object(text: str) -> dict[str, Any]:
    """Decode the first complete JSON object; do not glue later blobs onto it."""
    start = text.find("{")
    if start == -1:
        raise json.JSONDecodeError("Expecting value", text, 0)
    parsed, _end = json.JSONDecoder().raw_decode(text[start:])
    if not isinstance(parsed, dict):
        raise ValueError("LLM did not return a JSON object")
    return parsed


_LEVELS = {"beginner", "intermediate", "advanced"}
_CATEGORY_BY_KIND = {
    ItemKind.PAPER: "Research",
    ItemKind.MODEL: "Models",
    ItemKind.REPO: "Developer Tools",
    ItemKind.NEWS: "Other",
    ItemKind.DISCUSSION: "Other",
}


def _tldr(parsed: dict[str, Any]) -> str:
    return str(parsed.get("tldr") or parsed.get("summary_30s") or "").strip()


def _string_list(value: Any, limit: int) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(v).strip() for v in value if str(v).strip()][:limit]


def _facts(value: Any, limit: int = 6) -> dict[str, str]:
    if not isinstance(value, dict):
        return {}
    out: dict[str, str] = {}
    for key, val in value.items():
        label, text = str(key).strip(), str(val).strip()
        if label and text and text.lower() not in {"none", "n/a", "unknown", "not stated"}:
            out[label[:40]] = text[:300]
        if len(out) >= limit:
            break
    return out


def _safe_error(exc: Exception) -> str:
    """Error text for logs: status code / type only, never request headers."""
    if isinstance(exc, httpx.HTTPStatusError):
        return f"HTTP {exc.response.status_code}"
    return f"{type(exc).__name__}: {str(exc)[:200]}"


def _retry_after_seconds(response: httpx.Response) -> float | None:
    """Provider hint: the Retry-After header, else "try again in 4.5s" in the error text."""
    header = response.headers.get("retry-after")
    if header:
        try:
            return max(0.0, float(header))
        except ValueError:
            pass
    match = _TRY_AGAIN.search(_provider_message(response))
    if not match:
        return None
    minutes, number, unit = match.groups()
    seconds = float(number) / 1000 if unit.lower() == "ms" else float(number)
    return seconds + 60 * int(minutes or 0)


def _provider_message(response: httpx.Response) -> str:
    """The provider's own error text (e.g. which rate limit was hit). Never has secrets."""
    try:
        body = response.json()
    except ValueError:
        return response.text[:200]
    error = body.get("error") if isinstance(body, dict) else None
    if isinstance(error, dict):
        return str(error.get("message", ""))[:300]
    return str(error or "")[:300]
