import json

import httpx
import pytest

from app.adapters.llm import (
    LlmRouter,
    MockLlmClient,
    OpenAICompatibleLlmClient,
    UsageTracker,
    build_llm_client,
)
from app.adapters.llm.openai_compatible import parse_json_object
from app.adapters.llm.usage import estimate_cost
from app.core.settings import Settings
from app.domain.entities import ChatMessage, CollectedItem
from app.domain.enums import Category, SourceType
from app.domain.errors import LlmRateLimitedError

ITEM = CollectedItem(
    source_name="arXiv",
    source_type=SourceType.ARXIV,
    title="A small model that reads long papers",
    url="https://arxiv.org/abs/2612.00001",
    extracted_content="We present a 4B model that summarises long papers cheaply.",
)

GOOD_JSON = {
    "title": "Small model reads long papers",
    "summary_30s": "A 4B model that summarises long papers cheaply.",
    "problem": "Long papers are slow to read.",
    "how_it_works": "Fine-tuned small model.",
    "why_it_matters": "Cheap summaries.",
    "who_should_care": "Researchers",
    "category": "Research",
    "deep_dive": "Details",
    "uncertainty_notes": "",
    "relevance_score": 0.9,
}


def _client(handler, **kwargs) -> OpenAICompatibleLlmClient:
    return OpenAICompatibleLlmClient(
        name=kwargs.pop("name", "hf_router"),
        base_url="https://router.huggingface.co/v1",
        api_key=kwargs.pop("api_key", "hf_test"),
        model=kwargs.pop("model", "google/gemma-3-4b-it"),
        price_input_per_m=0.05,
        price_output_per_m=0.10,
        transport=httpx.MockTransport(handler),
        **kwargs,
    )


async def _no_sleep(seconds: float) -> None:
    return None


def _completion(content: str, prompt_tokens: int = 1000, completion_tokens: int = 400):
    return httpx.Response(
        200,
        json={
            "choices": [{"message": {"role": "assistant", "content": content}}],
            "usage": {"prompt_tokens": prompt_tokens, "completion_tokens": completion_tokens},
        },
    )


@pytest.mark.asyncio
async def test_explain_parses_json_and_records_cost():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["auth"] = request.headers["Authorization"]
        seen["body"] = json.loads(request.content)
        return _completion("```json\n" + json.dumps(GOOD_JSON) + "\n```")

    usage = UsageTracker()
    result = await _client(handler, usage=usage).explain(ITEM)
    assert result.category == Category.RESEARCH
    assert result.summary_30s.startswith("A 4B model")
    assert result.usage.input_tokens == 1000
    assert result.usage.cost_usd == pytest.approx(1000 * 0.05e-6 + 400 * 0.10e-6)
    assert seen["auth"] == "Bearer hf_test"
    assert seen["body"]["model"] == "google/gemma-3-4b-it"
    assert seen["body"]["response_format"] == {"type": "json_object"}
    snap = usage.snapshot()
    assert snap["total_calls"] == 1
    assert snap["by_model"][0]["operation"] == "summary"


V4_JSON = {
    "tldr": "A 4B model that summarises long papers cheaply.",
    "key_points": ["One.", "Two.", "Three.", "Four.", "Five.", "Six."],
    "use_it_if": "You read many papers on a small GPU.",
    "facts": {"Size": "4B", "Best result": "unknown", "Licence": " "},
    "level": "Advanced",
    "tags": ["Summarisation", "small models", "papers", "extra"],
    "not_stated": "Benchmarks.",
}


@pytest.mark.asyncio
async def test_explain_parses_the_v4_layered_card():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.update(json.loads(request.content))
        return _completion(json.dumps(V4_JSON))

    result = await _client(handler).explain(ITEM)
    assert result.summary_30s.startswith("A 4B model")
    assert result.kind == "paper"
    assert result.key_points == ["One.", "Two.", "Three.", "Four.", "Five."]
    assert result.use_it_if.startswith("You read")
    assert result.facts == {"Size": "4B"}  # empty and "unknown" values are dropped
    assert result.level == "advanced"
    assert result.tags == ["summarisation", "small models", "papers"]
    assert result.uncertainty_notes == "Benchmarks."
    assert result.category == Category.RESEARCH  # derived from the type, not asked of the model
    assert result.problem == "" and result.why_it_matters == ""
    user_message = seen["messages"][1]["content"]
    assert "We present a 4B model" in user_message and "Known facts" in user_message


@pytest.mark.asyncio
async def test_explain_falls_back_to_the_first_key_point_when_tldr_is_missing():
    def handler(request: httpx.Request) -> httpx.Response:
        return _completion(json.dumps({"key_points": ["a"]}))

    result = await _client(handler).explain(ITEM)
    assert result.summary_30s == "a"


@pytest.mark.asyncio
async def test_gpt_oss_gets_low_reasoning_effort():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.update(json.loads(request.content))
        return _completion("A short answer.")

    client = _client(handler, name="groq", model="openai/gpt-oss-20b")
    reply = await client.chat("system", [ChatMessage(role="user", content="hi")])
    assert reply.content == "A short answer."
    assert seen["reasoning_effort"] == "low"
    assert seen["messages"][0] == {"role": "system", "content": "system"}


@pytest.mark.asyncio
async def test_fallback_uses_second_provider_and_logs_failure():
    def failing(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, json={"error": "overloaded"})

    def ok(request: httpx.Request) -> httpx.Response:
        return _completion(json.dumps(GOOD_JSON))

    usage = UsageTracker()
    chain = LlmRouter(
        [
            _client(failing, usage=usage, sleep=_no_sleep),
            _client(ok, name="groq", model="openai/gpt-oss-20b", usage=usage),
        ]
    )
    result = await chain.explain(ITEM)
    assert result.model == "openai/gpt-oss-20b"
    rows = {r["provider"]: r for r in usage.snapshot()["by_model"]}
    assert rows["hf_router"]["failures"] == 3  # 503 is retried twice before falling back
    assert rows["groq"]["calls"] == 1


@pytest.mark.asyncio
async def test_fallback_raises_when_all_fail():
    def failing(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500)

    with pytest.raises(RuntimeError):
        await LlmRouter([_client(failing), _client(failing)]).explain(ITEM)


@pytest.mark.asyncio
async def test_missing_key_raises():
    client = _client(lambda r: _completion("{}"), api_key="")
    with pytest.raises(RuntimeError):
        await client.explain(ITEM)


def test_parse_json_object_variants():
    assert parse_json_object(json.dumps(GOOD_JSON))["category"] == "Research"
    wrapped = "Here you go:\n" + json.dumps(GOOD_JSON) + "\nThanks"
    assert parse_json_object(wrapped)["title"]
    with pytest.raises(ValueError):
        parse_json_object('{"title": "no summary"}')
    fallback = parse_json_object('{"title": "x", "key_points": ["First point"]}')
    assert fallback["tldr"] == "First point"
    two = json.dumps(GOOD_JSON) + "\n" + json.dumps({"title": "other", "tldr": "nope"})
    assert parse_json_object(two)["title"] == GOOD_JSON["title"]


def test_estimate_cost():
    assert estimate_cost(2000, 500, 0.05, 0.10) == pytest.approx(0.00015)


def test_registry_and_embeddings_factory_respect_keys():
    from app.adapters.embeddings.factory import build_embedder
    from app.adapters.llm.registry import specs_from_settings

    assert specs_from_settings(Settings(use_mock_llm=False, llm_provider="groq")) == []
    specs = specs_from_settings(
        Settings(use_mock_llm=False, llm_provider="groq", groq_api_key="gsk")
    )
    assert specs[0].name == "groq" and specs[0].summary.json_object is True
    assert build_embedder(Settings(gemini_api_key="")) is None
    assert build_embedder(Settings(gemini_api_key="k")) is not None


def test_factory_defaults_to_mock_without_keys():
    assert isinstance(build_llm_client(Settings()), MockLlmClient)
    no_keys = Settings(use_mock_llm=False, llm_provider="hf_router", hf_token="", groq_api_key="")
    assert isinstance(build_llm_client(no_keys), MockLlmClient)


def test_factory_builds_hf_primary_with_groq_fallback():
    settings = Settings(
        use_mock_llm=False, llm_provider="hf_router", hf_token="hf_x", groq_api_key="gsk_x"
    )
    client = build_llm_client(settings)
    assert isinstance(client, LlmRouter)
    assert client.chain == ["hf_router:google/gemma-3-4b-it", "groq:openai/gpt-oss-20b"]
    only_hf = Settings(
        use_mock_llm=False, llm_provider="hf_router", hf_token="hf_x", llm_fallback_provider="none"
    )
    single = build_llm_client(only_hf)
    # Always wrapped in the router (even one provider) so the daily token cap applies.
    assert isinstance(single, LlmRouter)
    assert single.chain == ["hf_router:google/gemma-3-4b-it"]
    assert single.name == "hf_router"


def test_factory_groq_primary_with_hf_fallback_as_in_render_blueprint():
    settings = Settings(
        use_mock_llm=False,
        llm_provider="groq",
        llm_fallback_provider="hf_router",
        groq_api_key="gsk_x",
        hf_token="hf_x",
    )
    client = build_llm_client(settings)
    assert isinstance(client, LlmRouter)
    assert client.chain == ["groq:openai/gpt-oss-20b", "hf_router:google/gemma-3-4b-it"]
    # Groq key only: HF is skipped (no token), so Groq runs alone.
    groq_only = Settings(use_mock_llm=False, llm_provider="groq", groq_api_key="gsk_x")
    assert build_llm_client(groq_only).name == "groq"
    # Blueprint default (USE_MOCK_LLM=true) stays on the mock even with a key present.
    mock_default = Settings(llm_provider="groq", groq_api_key="k")
    assert isinstance(build_llm_client(mock_default), MockLlmClient)


# --- rate limits (Groq free tier answers 429 when tokens-per-minute are used up) ---------


def _rate_limited(retry_after: str | None = "2", message: str | None = None) -> httpx.Response:
    headers = {"retry-after": retry_after} if retry_after else {}
    text = message or (
        "Rate limit reached for model openai/gpt-oss-20b on tokens per minute (TPM): "
        "Limit 8000, Used 7000, Requested 3000. Please try again in 4.5s."
    )
    return httpx.Response(429, headers=headers, json={"error": {"message": text}})


@pytest.mark.asyncio
async def test_429_is_retried_after_the_providers_wait_then_succeeds():
    calls = {"n": 0}
    slept: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] < 3:
            return _rate_limited("2")
        return _completion(json.dumps(GOOD_JSON))

    async def fake_sleep(seconds: float) -> None:
        slept.append(seconds)

    usage = UsageTracker()
    result = await _client(handler, usage=usage, sleep=fake_sleep).explain(ITEM)
    assert result.summary_30s.startswith("A 4B model")
    assert calls["n"] == 3
    assert [round(s) for s in slept] == [2, 2]
    rows = usage.snapshot()["by_model"][0]
    assert rows["failures"] == 2 and rows["calls"] == 3  # calls counts every attempt


@pytest.mark.asyncio
async def test_429_wait_is_read_from_the_error_text_when_no_header():
    slept: list[float] = []
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return _rate_limited(None) if calls["n"] == 1 else _completion(json.dumps(GOOD_JSON))

    async def fake_sleep(seconds: float) -> None:
        slept.append(seconds)

    await _client(handler, sleep=fake_sleep).explain(ITEM)
    assert slept and 4.5 <= slept[0] <= 5.0


@pytest.mark.asyncio
async def test_429_that_keeps_failing_raises_rate_limited_with_retry_hint():
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return _rate_limited("3")

    async def fake_sleep(seconds: float) -> None:
        return None

    with pytest.raises(LlmRateLimitedError) as info:
        await _client(handler, sleep=fake_sleep, max_retries=2).explain(ITEM)
    assert calls["n"] == 3  # first try + 2 retries
    assert info.value.retry_after == 3.0
    assert "tokens per minute" in str(info.value)


@pytest.mark.asyncio
async def test_429_with_a_long_wait_fails_fast_instead_of_hanging_the_request():
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return _rate_limited("600")  # e.g. daily quota

    async def fake_sleep(seconds: float) -> None:
        raise AssertionError("must not sleep for a long provider wait")

    with pytest.raises(LlmRateLimitedError):
        await _client(handler, sleep=fake_sleep).explain(ITEM)
    assert calls["n"] == 1


@pytest.mark.asyncio
async def test_other_http_errors_are_not_retried():
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(401, json={"error": {"message": "bad key"}})

    with pytest.raises(httpx.HTTPStatusError):
        await _client(handler).explain(ITEM)
    assert calls["n"] == 1
