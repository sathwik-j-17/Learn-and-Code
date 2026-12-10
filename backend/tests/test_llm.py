import json

import httpx
import pytest

from app.adapters.llm import (
    FallbackLlmClient,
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
    chain = FallbackLlmClient(
        [
            _client(failing, usage=usage),
            _client(ok, name="groq", model="openai/gpt-oss-20b", usage=usage),
        ]
    )
    result = await chain.explain(ITEM)
    assert result.model == "openai/gpt-oss-20b"
    rows = {r["provider"]: r for r in usage.snapshot()["by_model"]}
    assert rows["hf_router"]["failures"] == 1
    assert rows["groq"]["calls"] == 1


@pytest.mark.asyncio
async def test_fallback_raises_when_all_fail():
    def failing(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500)

    with pytest.raises(RuntimeError):
        await FallbackLlmClient([_client(failing), _client(failing)]).explain(ITEM)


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


def test_estimate_cost():
    assert estimate_cost(2000, 500, 0.05, 0.10) == pytest.approx(0.00015)


def test_factory_defaults_to_mock_without_keys():
    assert isinstance(build_llm_client(Settings()), MockLlmClient)
    no_keys = Settings(use_mock_llm=False, llm_provider="hf_router", hf_token="", groq_api_key="")
    assert isinstance(build_llm_client(no_keys), MockLlmClient)


def test_factory_builds_hf_primary_with_groq_fallback():
    settings = Settings(
        use_mock_llm=False, llm_provider="hf_router", hf_token="hf_x", groq_api_key="gsk_x"
    )
    client = build_llm_client(settings)
    assert isinstance(client, FallbackLlmClient)
    assert client.chain == ["hf_router:google/gemma-3-4b-it", "groq:openai/gpt-oss-20b"]
    only_hf = Settings(
        use_mock_llm=False, llm_provider="hf_router", hf_token="hf_x", llm_fallback_provider="none"
    )
    single = build_llm_client(only_hf)
    assert isinstance(single, OpenAICompatibleLlmClient)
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
    assert isinstance(client, FallbackLlmClient)
    assert client.chain == ["groq:openai/gpt-oss-20b", "hf_router:google/gemma-3-4b-it"]
    # Groq key only: HF is skipped (no token), so Groq runs alone.
    groq_only = Settings(use_mock_llm=False, llm_provider="groq", groq_api_key="gsk_x")
    assert build_llm_client(groq_only).name == "groq"
    # Blueprint default (USE_MOCK_LLM=true) stays on the mock even with a key present.
    mock_default = Settings(llm_provider="groq", groq_api_key="k")
    assert isinstance(build_llm_client(mock_default), MockLlmClient)
