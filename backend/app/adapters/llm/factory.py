import logging

from app.adapters.llm.budget import DailyTokenBudget, TokenLedger
from app.adapters.llm.mock import MockLlmClient
from app.adapters.llm.openai_compatible import OpenAICompatibleLlmClient
from app.adapters.llm.registry import extra_specs, primary_specs
from app.adapters.llm.router import LlmRouter
from app.adapters.llm.specs import ProviderSpec
from app.adapters.llm.usage import UsageTracker
from app.core.settings import Settings

logger = logging.getLogger(__name__)


def client_from_spec(spec: ProviderSpec, usage: UsageTracker) -> OpenAICompatibleLlmClient:
    return OpenAICompatibleLlmClient(
        name=spec.name,
        base_url=spec.base_url,
        api_key=spec.api_key,
        model=spec.model,
        price_input_per_m=spec.price_input_per_m,
        price_output_per_m=spec.price_output_per_m,
        timeout_seconds=spec.timeout_seconds,
        summary_max_tokens=spec.summary.max_tokens,
        chat_max_tokens=spec.chat.max_tokens,
        max_retries=spec.max_retries,
        retry_max_wait_seconds=spec.retry_max_wait_seconds,
        usage=usage,
        send_reasoning_effort=spec.send_reasoning_effort,
        summary_params=spec.summary,
        chat_params=spec.chat,
    )


def hf_router_client(settings: Settings, usage: UsageTracker) -> OpenAICompatibleLlmClient:
    """Hugging Face Inference Providers router; default model google/gemma-3-4b-it."""
    from app.adapters.llm.registry import _spec

    return client_from_spec(
        _spec(
            settings,
            name="hf_router",
            base_url=settings.hf_router_base_url,
            api_key=settings.hf_token,
            model=settings.hf_model,
            price_in=settings.hf_price_input_per_m,
            price_out=settings.hf_price_output_per_m,
        ),
        usage,
    )


def groq_client(settings: Settings, usage: UsageTracker) -> OpenAICompatibleLlmClient:
    """Groq; default model openai/gpt-oss-20b."""
    from app.adapters.llm.registry import _spec

    return client_from_spec(
        _spec(
            settings,
            name="groq",
            base_url=settings.groq_base_url,
            api_key=settings.groq_api_key,
            model=settings.groq_model,
            price_in=settings.groq_price_input_per_m,
            price_out=settings.groq_price_output_per_m,
        ),
        usage,
    )


def optional_fallbacks(settings: Settings, usage: UsageTracker) -> list:
    """Extra free providers, each only when its key is configured (see .env.example)."""
    return [client_from_spec(spec, usage) for spec in extra_specs(settings)]


def build_llm_client(  # noqa: ANN201
    settings: Settings, usage: UsageTracker | None = None, ledger: TokenLedger | None = None
):
    """Mock by default. Otherwise an LlmRouter over keyed ProviderSpecs."""
    usage = usage or UsageTracker()
    if settings.use_mock_llm or settings.llm_provider == "mock":
        return MockLlmClient()

    clients = []
    for spec in primary_specs(settings):
        clients.append(client_from_spec(spec, usage))
    if not clients:
        # Keep the previous warning behaviour for missing keys.
        for name in (settings.llm_provider, settings.llm_fallback_provider):
            if name and name not in {"", "none", "mock"}:
                logger.warning("LLM provider %s skipped: API key is not set", name)
        logger.warning("No LLM provider has a key; falling back to the mock LLM")
        return MockLlmClient()
    clients.extend(optional_fallbacks(settings, usage))
    return LlmRouter(
        clients,
        budget=DailyTokenBudget(settings.llm_daily_token_cap, ledger),
        summary_output_tokens=settings.llm_summary_max_tokens,
        chat_output_tokens=settings.llm_chat_max_tokens,
    )
