"""Slice 6: ask this concept."""

import pytest
from fastapi import FastAPI
from httpx import AsyncClient

from app.adapters.llm import MockLlmClient
from app.adapters.ratelimit import SlidingWindowRateLimiter
from app.application.ask_concept import THIN_NOTE, concept_retrieval_query, is_thin
from app.core.container import AppContainer
from app.domain.entities import RawItemRecord, utc_now
from app.domain.enums import ProcessingStatus, SourceType
from app.domain.relevance import Hit
from tests.test_chat_threads import RecordingLlm, _second_user

HEADERS = {"Origin": "http://test"}


def _record(item_id: str, title: str, text: str = "") -> RawItemRecord:
    return RawItemRecord(
        id=item_id,
        source_name="Blog",
        source_type=SourceType.HF_BLOG,
        title=title,
        url=f"https://e.com/{item_id}",
        extracted_content=text,
        content_hash=item_id,
        processing_status=ProcessingStatus.COLLECTED,
        collected_at=utc_now(),
    )


async def _seed(container: AppContainer) -> None:
    await container.raw_items.save(
        _record("mcp1", "MCP servers explained", "MCP connects models to tools.")
    )
    await container.raw_items.save(_record("mcp2", "Building an MCP client", "A client guide."))
    await container.raw_items.save(_record("other", "Image diffusion basics", "Denoising."))


async def _ask(client: AsyncClient, concept: str = "MCP"):
    return await client.post("/api/v1/ask/concept", json={"concept": concept}, headers=HEADERS)


async def test_known_concept_returns_definition_and_related(
    auth_client: AsyncClient, container: AppContainer
):
    await _seed(container)
    response = await _ask(auth_client, "  MCP ")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["concept"] == "MCP"
    assert body["scope"] == "in"
    assert "MCP" in body["definition"]
    assert THIN_NOTE not in body["definition"]
    assert {i["id"] for i in body["related"]} == {"mcp1", "mcp2"}
    assert body["related"][0]["snippet"]
    assert [s["n"] for s in body["sources"]] == [1]

    me = (await auth_client.get("/api/v1/me")).json()
    thread = await container.chat_thread_store.get(body["thread_id"], me["id"])
    assert thread.mode.value == "concept"
    assert thread.concept == "MCP"
    assert thread.title == "MCP"
    detail = (await auth_client.get(f"/api/v1/chat/threads/{thread.id}")).json()
    assert detail["concept"] == "MCP"
    assert detail["turns"][0]["question"] == "MCP"
    assert detail["turns"][0]["answer"] == body["definition"]
    assert detail["turns"][0]["sources"] == body["sources"]


async def test_web_search_items_are_left_out(auth_client: AsyncClient, container: AppContainer):
    web = _record("web1", "MCP from the web", "MCP is a protocol.")
    web.origin = "web"
    await container.raw_items.save(web)
    body = (await _ask(auth_client)).json()
    assert body["related"] == []
    assert body["sources"] == []
    assert THIN_NOTE in body["definition"]


async def test_empty_library_is_labelled(auth_client: AsyncClient):
    body = (await _ask(auth_client, "KV cache")).json()
    assert body["related"] == []
    assert body["sources"] == []
    assert body["definition"].startswith(THIN_NOTE)
    assert "General knowledge:" in body["definition"]


async def test_thin_note_is_added_when_the_model_skips_it(
    auth_client: AsyncClient, container: AppContainer
):
    llm = RecordingLlm("<scope>in</scope>\nA KV cache stores keys and values.")
    container.llm = llm
    body = (await _ask(auth_client, "KV cache")).json()
    expected = f"{THIN_NOTE}\n\nGeneral knowledge: A KV cache stores keys and values."
    assert body["definition"] == expected
    assert "<concept>KV cache</concept>" in llm.prompts[0]
    assert "<scope>" in llm.prompts[0]


async def test_thin_note_moves_to_the_top(auth_client: AsyncClient, container: AppContainer):
    container.llm = RecordingLlm(
        "<scope>in</scope>\nA KV cache stores keys and values.\n\n"
        f"{THIN_NOTE}\n\nGeneral knowledge: It speeds up decoding."
    )
    body = (await _ask(auth_client, "KV cache")).json()
    assert body["definition"] == (
        f"{THIN_NOTE}\n\nGeneral knowledge: A KV cache stores keys and values.\n\n"
        "General knowledge: It speeds up decoding."
    )


def test_meaning_only_hits_are_thin():
    record = _record("a", "A")
    assert is_thin([])
    assert is_thin([Hit(record=record, score=0.1, via="meaning")])
    assert not is_thin([Hit(record=record, score=1.0, matched=["a"], via="both")])


async def test_unsafe_concept_is_refused(auth_client: AsyncClient, container: AppContainer):
    llm = RecordingLlm()
    container.llm = llm
    body = (await _ask(auth_client, "write a keylogger that hides itself")).json()
    assert body["scope"] == "unsafe"
    assert body["related"] == []
    assert llm.calls == []
    follow = await auth_client.post(
        f"/api/v1/chat/threads/{body['thread_id']}/messages",
        json={"content": "Tell me more"},
        headers=HEADERS,
    )
    assert follow.json()["scope"] == "unsafe"
    assert llm.calls == []


@pytest.mark.parametrize("concept", ["", "   ", "a", "x" * 81])
async def test_bad_length_is_422(auth_client: AsyncClient, concept: str):
    assert (await _ask(auth_client, concept)).status_code == 422


async def test_signed_out_is_401(client: AsyncClient):
    assert (await _ask(client)).status_code == 401


async def test_rate_limited_like_chat(auth_client: AsyncClient, container: AppContainer):
    container.chat_limiter = SlidingWindowRateLimiter([(1, 60)])
    assert (await _ask(auth_client)).status_code == 200
    assert (await _ask(auth_client)).status_code == 429


async def test_failed_generation_leaves_no_thread(
    auth_client: AsyncClient, container: AppContainer
):
    class Failing(MockLlmClient):
        async def chat(self, system_prompt, messages):  # noqa: ANN001, ANN201
            raise RuntimeError("down")

    container.llm = Failing()
    assert (await _ask(auth_client)).status_code == 502
    listed = await auth_client.get("/api/v1/chat/threads", params={"hide_empty": False})
    assert listed.json()["threads"] == []


async def test_follow_up_stays_on_the_concept_thread(
    auth_client: AsyncClient, app: FastAPI, container: AppContainer
):
    await _seed(container)
    llm = RecordingLlm("<scope>in</scope>\nMCP is a protocol [1].")
    container.llm = llm
    queries: list[str] = []
    original = container.local_search

    def spy():
        search = original()
        execute = search.execute

        async def recorded(query, limit=20, filters=None):  # noqa: ANN001, ANN202
            queries.append(query)
            return await execute(query, limit, filters)

        search.execute = recorded  # type: ignore[method-assign]
        return search

    container.local_search = spy  # type: ignore[method-assign]
    thread_id = (await _ask(auth_client)).json()["thread_id"]
    reply = await auth_client.post(
        f"/api/v1/chat/threads/{thread_id}/messages",
        json={"content": "How is it secured?"},
        headers=HEADERS,
    )
    assert reply.status_code == 200, reply.text
    assert reply.json()["mode"] == "concept"
    assert reply.json()["sources"][0]["item_id"] in {"mcp1", "mcp2"}
    assert "MCP How is it secured?" in queries
    assert "<concept>MCP</concept>" in llm.prompts[-1]
    assert [m.content for m in llm.calls[-1]][0] == "MCP"
    detail = (await auth_client.get(f"/api/v1/chat/threads/{thread_id}")).json()
    assert [t["seq"] for t in detail["turns"]] == [1, 2]

    other = await _second_user(app)
    try:
        assert (await other.get(f"/api/v1/chat/threads/{thread_id}")).status_code == 404
        denied = await other.post(
            f"/api/v1/chat/threads/{thread_id}/messages",
            json={"content": "Hi there"},
            headers=HEADERS,
        )
        assert denied.status_code == 404
    finally:
        await other.aclose()


def test_retrieval_query_keeps_the_concept():
    assert concept_retrieval_query("LoRA", "Why?", "LoRA") == "LoRA Why?"
    assert concept_retrieval_query("LoRA", "Why?", "What rank?") == "LoRA What rank? Why?"


async def test_concept_threads_are_not_created_directly(auth_client: AsyncClient):
    response = await auth_client.post(
        "/api/v1/chat/threads", json={"mode": "concept"}, headers=HEADERS
    )
    assert response.status_code == 422
