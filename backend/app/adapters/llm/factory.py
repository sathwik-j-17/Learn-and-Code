import logging

from app.adapters.llm.budget import DailyTokenBudget, TokenLedger
from app.adapters.llm.mock import MockLlmClient
from app.adapters.llm.openai_compatible import OpenAICompatibleLlmClient
from app.adapters.llm.router import LlmRouter
from app.adapters.llm.usage import UsageTracker
from app.core.settings import Settings

logger = logging.getLogger(__name__)


def hf_router_client(settings: Settings, usage: UsageTracker) -> OpenAICompatibleLlmClient:
    """Hugging Face Inference Providers router; default model google/gemma-3-4b-it."""
    return OpenAICompatibleLlmClient(
        name="hf_router",
        base_url=settings.hf_router_base_url,
        api_key=settings.hf_token,
        model=settings.hf_model,
        price_input_per_m=settings.hf_price_input_per_m,
        price_output_per_m=settings.hf_price_output_per_m,
        timeout_seconds=settings.llm_timeout_seconds,
        summary_max_tokens=settings.llm_summary_max_tokens,
        chat_max_tokens=settings.llm_chat_max_tokens,
        max_retries=settings.llm_max_retries,
        retry_max_wait_seconds=settings.llm_retry_max_wait_seconds,
        usage=usage,
    )


def groq_client(settings: Settings, usage: UsageTracker) -> OpenAICompatibleLlmClient:
    """Groq; default model openai/gpt-oss-20b."""
    return OpenAICompatibleLlmClient(
        name="groq",
        base_url=settings.groq_base_url,
        api_key=settings.groq_api_key,
        model=settings.groq_model,
        price_input_per_m=settings.groq_price_input_per_m,
        price_output_per_m=settings.groq_price_output_per_m,
        timeout_seconds=settings.llm_timeout_seconds,
        summary_max_tokens=settings.llm_summary_max_tokens,
        chat_max_tokens=settings.llm_chat_max_tokens,
        max_retries=settings.llm_max_retries,
        retry_max_wait_seconds=settings.llm_retry_max_wait_seconds,
        usage=usage,
    )


def _extra_client(
    settings: Settings,
    usage: UsageTracker,
    *,
    name: str,
    base_url: str,
    api_key: str,
    model: str,
    send_reasoning_effort: bool = True,
) -> OpenAICompatibleLlmClient:
    return OpenAICompatibleLlmClient(
        name=name,
        base_url=base_url,
        api_key=api_key,
        model=model,
        timeout_seconds=settings.llm_timeout_seconds,
        summary_max_tokens=settings.llm_summary_max_tokens,
        chat_max_tokens=settings.llm_chat_max_tokens,
        max_retries=0,  # fail over fast: the router moves on to the next free provider
        retry_max_wait_seconds=settings.llm_retry_max_wait_seconds,
        usage=usage,
        send_reasoning_effort=send_reasoning_effort,
    )


def optional_fallbacks(settings: Settings, usage: UsageTracker) -> list:
    """Extra free providers, each only when its key is configured (see .env.example)."""
    clients = []
    if settings.groq_api_key:
        models = [m.strip() for m in settings.groq_fallback_models.split(",") if m.strip()]
        for model in models:
            if model != settings.groq_model:
                clients.append(
                    _extra_client(
                        settings,
                        usage,
                        name="groq",
                        base_url=settings.groq_base_url,
                        api_key=settings.groq_api_key,
                        model=model,
                    )
                )
    if settings.gemini_api_key:
        clients.append(
            _extra_client(
                settings,
                usage,
                name="gemini",
                base_url=settings.gemini_base_url,
                api_key=settings.gemini_api_key,
                model=settings.gemini_model,
                send_reasoning_effort=False,
            )
        )
    if settings.openrouter_api_key:
        clients.append(
            _extra_client(
                settings,
                usage,
                name="openrouter",
                base_url=settings.openrouter_base_url,
                api_key=settings.openrouter_api_key,
                model=settings.openrouter_model,
                send_reasoning_effort=False,
            )
        )
    return clients


_BUILDERS = {
    "hf_router": (hf_router_client, "hf_token"),
    "groq": (groq_client, "groq_api_key"),
    "openai_compatible": (OpenAICompatibleLlmClient.from_settings, "llm_api_key"),
}


def build_llm_client(  # noqa: ANN201
    settings: Settings, usage: UsageTracker | None = None, ledger: TokenLedger | None = None
):
    """Mock by default. Otherwise an LlmRouter over: primary, fallback, extra Groq models,
    then Gemini / OpenRouter when their keys are set, all under LLM_DAILY_TOKEN_CAP.

    Providers without a key are skipped; if none has a key we log a warning and use
    the mock client, so local dev never needs secrets.
    """
    usage = usage or UsageTracker()
    if settings.use_mock_llm or settings.llm_provider == "mock":
        return MockLlmClient()

    order = [settings.llm_provider]
    fallback = settings.llm_fallback_provider
    if fallback and fallback != "none" and fallback not in order:
        order.append(fallback)

    clients = []
    for name in order:
        builder, key_field = _BUILDERS[name]
        if not getattr(settings, key_field):
            logger.warning("LLM provider %s skipped: %s is not set", name, key_field.upper())
            continue
        clients.append(builder(settings, usage))

    if not clients:
        logger.warning("No LLM provider has a key; falling back to the mock LLM")
        return MockLlmClient()
    clients.extend(optional_fallbacks(settings, usage))
    return LlmRouter(
        clients,
        budget=DailyTokenBudget(settings.llm_daily_token_cap, ledger),
        summary_output_tokens=settings.llm_summary_max_tokens,
        chat_output_tokens=settings.llm_chat_max_tokens,
    )
