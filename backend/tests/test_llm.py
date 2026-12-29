import json

import httpx
import pytest

from app.adapters.llm import (
    OpenAICompatibleLlmClient,
    UsageTracker,
    build_llm_client,
)
from app.adapters.llm.openai_compatible import parse_json_object
from app.adapters.llm.usage import estimate_cost
from app.domain.entities import CollectedItem
from app.domain.enums import Category, SourceType
from app.domain.errors import LlmRateLimitedError
from tests.conftest import IsolatedSettings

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
async def test_explain_rejects_json_without_a_tldr():
    def handler(request: httpx.Request) -> httpx.Response:
        return _completion(json.dumps({"key_points": ["a"]}))

    with pytest.raises(ValueError):
        await _client(handler).explain(ITEM)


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


def test_gateway_rejects_missing_credentials_and_non_https():
    for url in ("", "http://example.test", "https://example.test?key=bad"):
        with pytest.raises(ValueError):
            build_llm_client(IsolatedSettings(ai_gateway_base_url=url, ai_gateway_api_key="x"))
    with pytest.raises(ValueError):
        build_llm_client(IsolatedSettings(ai_gateway_base_url="https://example.test"))


async def test_gateway_routes_and_budget(monkeypatch):
    settings = IsolatedSettings(
        ai_gateway_base_url="https://gateway.test/openai/v1",
        ai_gateway_api_key="test",
        ai_chat_model="route:chat",
        ai_summary_model="route:summary",
    )
    client = build_llm_client(settings)
    seen = []

    async def respond(self, url, **kwargs):
        assert url == "https://gateway.test/openai/v1/chat/completions"
        assert kwargs["headers"]["Authorization"] == "Bearer test"
        model = kwargs["json"]["model"]
        seen.append(model)
        response = _completion('{"tldr":"A useful paper."}' if model == "route:summary" else "OK")
        response.request = httpx.Request("POST", url)
        return response

    monkeypatch.setattr(httpx.AsyncClient, "post", respond)
    await client.explain(ITEM)
    await client.chat("question", [])
    for task in ("memory", "concept", "deep_dive"):
        scoped = client.for_task(task)
        assert scoped.budget is client.budget
        await scoped.chat("question", [])
    assert seen == [
        "route:summary",
        "route:chat",
        "route:radar-memory",
        "route:radar-concept",
        "route:radar-reasoning",
    ]
    assert (await client.budget.snapshot())["used"] > 0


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
