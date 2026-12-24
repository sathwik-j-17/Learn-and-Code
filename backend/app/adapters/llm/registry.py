"""Build ordered ProviderSpec lists from Settings. Existing env names stay the same."""

from app.adapters.llm.specs import ProviderSpec, TaskParams
from app.core.settings import Settings


def _tasks(settings: Settings) -> tuple[TaskParams, TaskParams]:
    return (
        TaskParams(
            temperature=0.2, max_tokens=settings.llm_summary_max_tokens, json_object=True
        ),
        TaskParams(temperature=0.4, max_tokens=settings.llm_chat_max_tokens, json_object=False),
    )


def _spec(
    settings: Settings,
    *,
    name: str,
    base_url: str,
    api_key: str,
    model: str,
    price_in: float = 0.0,
    price_out: float = 0.0,
    send_reasoning_effort: bool = True,
    max_retries: int | None = None,
) -> ProviderSpec:
    summary, chat = _tasks(settings)
    return ProviderSpec(
        name=name,
        base_url=base_url,
        api_key=api_key,
        model=model,
        price_input_per_m=price_in,
        price_output_per_m=price_out,
        send_reasoning_effort=send_reasoning_effort,
        max_retries=settings.llm_max_retries if max_retries is None else max_retries,
        timeout_seconds=settings.llm_timeout_seconds,
        retry_max_wait_seconds=settings.llm_retry_max_wait_seconds,
        summary=summary,
        chat=chat,
    )


def primary_specs(settings: Settings) -> list[ProviderSpec]:
    catalog = {
        "hf_router": _spec(
            settings,
            name="hf_router",
            base_url=settings.hf_router_base_url,
            api_key=settings.hf_token,
            model=settings.hf_model,
            price_in=settings.hf_price_input_per_m,
            price_out=settings.hf_price_output_per_m,
        ),
        "groq": _spec(
            settings,
            name="groq",
            base_url=settings.groq_base_url,
            api_key=settings.groq_api_key,
            model=settings.groq_model,
            price_in=settings.groq_price_input_per_m,
            price_out=settings.groq_price_output_per_m,
        ),
        "openai_compatible": _spec(
            settings,
            name="openai_compatible",
            base_url=settings.llm_base_url,
            api_key=settings.llm_api_key,
            model=settings.llm_model,
            price_in=settings.llm_price_input_per_m,
            price_out=settings.llm_price_output_per_m,
        ),
    }
    order = [settings.llm_provider]
    fallback = settings.llm_fallback_provider
    if fallback and fallback != "none" and fallback not in order:
        order.append(fallback)
    specs: list[ProviderSpec] = []
    for name in order:
        spec = catalog.get(name)
        if spec is None:
            continue
        if not spec.api_key:
            continue
        specs.append(spec)
    return specs


def extra_specs(settings: Settings) -> list[ProviderSpec]:
    extras: list[ProviderSpec] = []
    if settings.groq_api_key:
        for model in (m.strip() for m in settings.groq_fallback_models.split(",") if m.strip()):
            if model != settings.groq_model:
                extras.append(
                    _spec(
                        settings,
                        name="groq",
                        base_url=settings.groq_base_url,
                        api_key=settings.groq_api_key,
                        model=model,
                        price_in=settings.groq_price_input_per_m,
                        price_out=settings.groq_price_output_per_m,
                        max_retries=0,
                    )
                )
    if settings.gemini_api_key:
        extras.append(
            _spec(
                settings,
                name="gemini",
                base_url=settings.gemini_base_url,
                api_key=settings.gemini_api_key,
                model=settings.gemini_model,
                send_reasoning_effort=False,
                max_retries=0,
            )
        )
    if settings.openrouter_api_key:
        extras.append(
            _spec(
                settings,
                name="openrouter",
                base_url=settings.openrouter_base_url,
                api_key=settings.openrouter_api_key,
                model=settings.openrouter_model,
                send_reasoning_effort=False,
                max_retries=0,
            )
        )
    return extras


def specs_from_settings(settings: Settings) -> list[ProviderSpec]:
    """Primary, fallback, extra Groq models, then optional keyed providers."""
    return [*primary_specs(settings), *extra_specs(settings)]
