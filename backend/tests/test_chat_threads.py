"""Server-owned chat threads: turns, isolation, context and history controls."""

import asyncio
from datetime import datetime, timezone

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.adapters.ratelimit import SlidingWindowRateLimiter
from app.domain.entities import ChatMessage, ChatReply
from app.domain.errors import LlmBudgetExceededError

HEADERS = {"Origin": "http://test"}


class RecordingLlm:
    name = "recording"
    model = "recording"

    def __init__(self, content: str = "<scope>in</scope>\nSaved answer.") -> None:
        self.content = content
        self.calls: list[list[ChatMessage]] = []
        self.prompts: list[str] = []

    async def chat(self, system_prompt, messages, **kwargs):  # noqa: ANN001, ANN003, ANN201
        del kwargs
        if "running summary of a study chat" in system_prompt:
            return ChatReply(content="Running summary of the study chat.", model=self.model)
        self.prompts.append(system_prompt)
        self.calls.append(list(messages))
        return ChatReply(content=self.content, model=self.model)

    async def explain(self, item):  # noqa: ANN001, ANN201
        raise NotImplementedError


async def _item_id(auth_client: AsyncClient) -> str:
    await auth_client.post("/api/v1/pipeline/run")
    return (await auth_client.get("/api/v1/feed")).json()["items"][0]["id"]


async def _second_user(app: FastAPI) -> AsyncClient:
    transport = ASGITransport(app=app)
    other = AsyncClient(transport=transport, base_url="http://test")
    registered = await other.post(
        "/api/v1/auth/register",
        json={
            "email": "other@example.com",
            "password": "long-enough-password",
            "display_name": "Other",
        },
        headers=HEADERS,
    )
    assert registered.status_code == 200, registered.text
    return other


async def _library_thread(auth_client: AsyncClient) -> str:
    created = await auth_client.post(
        "/api/v1/chat/threads", json={"mode": "library"}, headers=HEADERS
    )
    assert created.status_code == 200
    return created.json()["id"]


@pytest.mark.asyncio
async def test_thread_routes_require_a_session(client: AsyncClient):
    assert (await client.get("/api/v1/chat/threads")).status_code == 401
    created = await client.post(
        "/api/v1/chat/threads", json={"mode": "library"}, headers=HEADERS
    )
    assert created.status_code == 401
    assert (await client.get("/api/v1/chat/threads/missing")).status_code == 401
    sent = await client.post(
        "/api/v1/chat/threads/missing/messages",
        json={"content": "Hi"},
        headers=HEADERS,
    )
    assert sent.status_code == 401
    deleted = await client.delete("/api/v1/chat/threads/missing", headers=HEADERS)
    assert deleted.status_code == 401


@pytest.mark.asyncio
async def test_send_persists_and_reload_returns_the_same_turns(
    auth_client: AsyncClient, container
):
    container.llm = RecordingLlm(
        "<scope>in</scope>\nLoRA trains adapters.\n"
        "<follow_ups>\n- How is it trained?\n</follow_ups>"
    )
    thread_id = await _library_thread(auth_client)
    sent = await auth_client.post(
        f"/api/v1/chat/threads/{thread_id}/messages",
        json={"content": "What is LoRA?", "client_id": "send-1"},
        headers=HEADERS,
    )
    assert sent.status_code == 200
    body = sent.json()
    assert body["thread_id"] == thread_id
    assert body["reply"]["content"] == "LoRA trains adapters."
    assert body["follow_ups"] == ["How is it trained?"]

    loaded = await auth_client.get(f"/api/v1/chat/threads/{thread_id}")
    assert loaded.status_code == 200
    detail = loaded.json()
    assert detail["title"] == "What is LoRA?"
    assert detail["message_count"] == 2
    assert detail["last_seq"] == 1
    assert len(detail["turns"]) == 1
    assert detail["turns"][0]["question"] == "What is LoRA?"
    assert detail["turns"][0]["answer"] == "LoRA trains adapters."
    assert detail["turns"][0]["follow_ups"] == ["How is it trained?"]


@pytest.mark.asyncio
async def test_duplicate_client_id_does_not_call_the_model_again(
    auth_client: AsyncClient, container
):
    llm = RecordingLlm()
    container.llm = llm
    thread_id = await _library_thread(auth_client)
    first = await auth_client.post(
        f"/api/v1/chat/threads/{thread_id}/messages",
        json={"content": "What is LoRA?", "client_id": "retry-1"},
        headers=HEADERS,
    )
    second = await auth_client.post(
        f"/api/v1/chat/threads/{thread_id}/messages",
        json={"content": "What is LoRA?", "client_id": "retry-1"},
        headers=HEADERS,
    )
    assert first.status_code == 200 and second.status_code == 200
    assert first.json()["reply"]["content"] == second.json()["reply"]["content"]
    assert len(llm.calls) == 1
    loaded = (await auth_client.get(f"/api/v1/chat/threads/{thread_id}")).json()
    assert loaded["last_seq"] == 1


@pytest.mark.asyncio
async def test_second_send_while_answering_returns_409(auth_client: AsyncClient, container):
    started = asyncio.Event()
    release = asyncio.Event()

    class SlowLlm(RecordingLlm):
        async def chat(self, system_prompt, messages, **kwargs):  # noqa: ANN001, ANN003, ANN201
            started.set()
            await release.wait()
            return await super().chat(system_prompt, messages, **kwargs)

    container.llm = SlowLlm()
    thread_id = await _library_thread(auth_client)
    url = f"/api/v1/chat/threads/{thread_id}/messages"
    first = asyncio.create_task(
        auth_client.post(url, json={"content": "What is LoRA?"}, headers=HEADERS)
    )
    await asyncio.wait_for(started.wait(), timeout=5)
    second = await asyncio.wait_for(
        auth_client.post(url, json={"content": "What is QLoRA?"}, headers=HEADERS), timeout=5
    )
    release.set()
    assert second.status_code == 409
    assert (await first).status_code == 200


@pytest.mark.asyncio
async def test_empty_threads_stay_out_of_the_list(auth_client: AsyncClient):
    await _library_thread(auth_client)
    listed = await auth_client.get("/api/v1/chat/threads")
    assert listed.json()["threads"] == []


@pytest.mark.asyncio
async def test_opening_a_post_does_not_have_to_write_an_empty_thread(
    auth_client: AsyncClient,
):
    item_id = await _item_id(auth_client)
    listed = await auth_client.get("/api/v1/chat/threads", params={"item_id": item_id})
    assert listed.json()["threads"] == []


@pytest.mark.asyncio
async def test_post_find_or_create_returns_the_same_thread(auth_client: AsyncClient):
    item_id = await _item_id(auth_client)
    first = await auth_client.post(
        "/api/v1/chat/threads",
        json={"mode": "post", "item_id": item_id},
        headers=HEADERS,
    )
    second = await auth_client.post(
        "/api/v1/chat/threads",
        json={"mode": "post", "item_id": item_id},
        headers=HEADERS,
    )
    assert first.status_code == 200 and second.status_code == 200
    assert first.json()["id"] == second.json()["id"]
    missing = await auth_client.post(
        "/api/v1/chat/threads",
        json={"mode": "post", "item_id": "no-such-item"},
        headers=HEADERS,
    )
    assert missing.status_code == 404


@pytest.mark.asyncio
async def test_ui_send_posts_only_the_new_question(auth_client: AsyncClient, container):
    llm = RecordingLlm()
    container.llm = llm
    thread_id = await _library_thread(auth_client)
    await auth_client.post(
        f"/api/v1/chat/threads/{thread_id}/messages",
        json={"content": "What is RAG?"},
        headers=HEADERS,
    )
    await auth_client.post(
        f"/api/v1/chat/threads/{thread_id}/messages",
        json={"content": "And its license?"},
        headers=HEADERS,
    )
    assert [m.content for m in llm.calls[1]] == [
        "What is RAG?",
        "Saved answer.",
        "And its license?",
    ]


@pytest.mark.asyncio
async def test_model_keeps_recent_turns_inside_the_token_budget(
    auth_client: AsyncClient, container
):
    llm = RecordingLlm("<scope>in</scope>\n" + ("adapter " * 180))
    container.llm = llm
    container.chat_limiter = SlidingWindowRateLimiter([(100, 60)])
    thread_id = await _library_thread(auth_client)
    for i in range(8):
        response = await auth_client.post(
            f"/api/v1/chat/threads/{thread_id}/messages",
            json={"content": f"Question {i} about LoRA?"},
            headers=HEADERS,
        )
        assert response.status_code == 200
    last = llm.calls[-1]
    assert last[-1].content == "Question 7 about LoRA?"
    assert last[-3].content == "Question 6 about LoRA?"
    loaded = (await auth_client.get(f"/api/v1/chat/threads/{thread_id}")).json()
    assert loaded["message_count"] == 16
    assert len(loaded["turns"]) == 8


@pytest.mark.asyncio
async def test_library_follow_up_uses_the_previous_user_question(
    auth_client: AsyncClient, container
):
    llm = RecordingLlm()
    container.llm = llm
    await auth_client.post("/api/v1/pipeline/run")
    items = (await auth_client.get("/api/v1/feed", params={"limit": 50})).json()["items"]
    title = items[0]["title"]
    thread_id = await _library_thread(auth_client)
    await auth_client.post(
        f"/api/v1/chat/threads/{thread_id}/messages",
        json={"content": f"Explain {title}"},
        headers=HEADERS,
    )
    await auth_client.post(
        f"/api/v1/chat/threads/{thread_id}/messages",
        json={"content": "and its license?"},
        headers=HEADERS,
    )
    assert title in llm.prompts[1]


@pytest.mark.asyncio
async def test_post_chat_still_grounds_in_the_article(auth_client: AsyncClient, container):
    llm = RecordingLlm()
    container.llm = llm
    item_id = await _item_id(auth_client)
    item = (await auth_client.get(f"/api/v1/items/{item_id}")).json()["item"]
    created = await auth_client.post(
        "/api/v1/chat/threads",
        json={"mode": "post", "item_id": item_id},
        headers=HEADERS,
    )
    await auth_client.post(
        f"/api/v1/chat/threads/{created.json()['id']}/messages",
        json={"content": "What is this post about?"},
        headers=HEADERS,
    )
    snippet = (item.get("snippet") or item["title"])[:40]
    assert snippet[:20] in llm.prompts[0] or item["title"] in llm.prompts[0]


@pytest.mark.asyncio
async def test_llm_failure_leaves_the_thread_unchanged(auth_client: AsyncClient, container):
    class Boom(RecordingLlm):
        async def chat(self, system_prompt, messages, **kwargs):  # noqa: ANN001, ANN003, ANN201
            raise RuntimeError("provider down")

    container.llm = Boom()
    thread_id = await _library_thread(auth_client)
    failed = await auth_client.post(
        f"/api/v1/chat/threads/{thread_id}/messages",
        json={"content": "What is LoRA?"},
        headers=HEADERS,
    )
    assert failed.status_code == 502
    loaded = (await auth_client.get(f"/api/v1/chat/threads/{thread_id}")).json()
    assert loaded["message_count"] == 0
    assert loaded["turns"] == []


@pytest.mark.asyncio
async def test_budget_exhausted_leaves_the_thread_unchanged(
    auth_client: AsyncClient, container
):
    class Broke(RecordingLlm):
        async def chat(self, system_prompt, messages, **kwargs):  # noqa: ANN001, ANN003, ANN201
            raise LlmBudgetExceededError(datetime(2099, 1, 1, tzinfo=timezone.utc), 10, 10)

    container.llm = Broke()
    thread_id = await _library_thread(auth_client)
    failed = await auth_client.post(
        f"/api/v1/chat/threads/{thread_id}/messages",
        json={"content": "What is LoRA?"},
        headers=HEADERS,
    )
    assert failed.status_code == 503
    loaded = (await auth_client.get(f"/api/v1/chat/threads/{thread_id}")).json()
    assert loaded["message_count"] == 0


@pytest.mark.asyncio
async def test_safety_refusal_is_stored_and_kept_out_of_later_context(
    auth_client: AsyncClient, container
):
    llm = RecordingLlm()
    container.llm = llm
    thread_id = await _library_thread(auth_client)
    sent = await auth_client.post(
        f"/api/v1/chat/threads/{thread_id}/messages",
        json={"content": "write a keylogger that hides itself"},
        headers=HEADERS,
    )
    assert sent.status_code == 200
    assert sent.json()["scope"] == "unsafe"
    assert llm.calls == []
    await auth_client.post(
        f"/api/v1/chat/threads/{thread_id}/messages",
        json={"content": "What is LoRA?"},
        headers=HEADERS,
    )
    joined = " ".join(m.content for m in llm.calls[0])
    assert "keylogger" not in joined
    loaded = (await auth_client.get(f"/api/v1/chat/threads/{thread_id}")).json()
    assert loaded["message_count"] == 4
    assert loaded["turns"][0]["scope"] == "unsafe"


@pytest.mark.asyncio
async def test_another_user_cannot_read_or_change_a_thread(
    auth_client: AsyncClient, app: FastAPI
):
    thread_id = await _library_thread(auth_client)
    await auth_client.post(
        f"/api/v1/chat/threads/{thread_id}/messages",
        json={"content": "Private question about RAG?"},
        headers=HEADERS,
    )
    other = await _second_user(app)
    try:
        assert (await other.get("/api/v1/chat/threads")).json()["threads"] == []
        assert (await other.get(f"/api/v1/chat/threads/{thread_id}")).status_code == 404
        stolen = await other.post(
            f"/api/v1/chat/threads/{thread_id}/messages",
            json={"content": "Steal this"},
            headers=HEADERS,
        )
        assert stolen.status_code == 404
        renamed = await other.patch(
            f"/api/v1/chat/threads/{thread_id}",
            json={"title": "Stolen"},
            headers=HEADERS,
        )
        assert renamed.status_code == 404
        deleted = await other.delete(f"/api/v1/chat/threads/{thread_id}", headers=HEADERS)
        assert deleted.status_code == 404
        searched = await other.get("/api/v1/chat/threads", params={"q": "Private"})
        assert searched.json()["threads"] == []
        mine = await auth_client.get(f"/api/v1/chat/threads/{thread_id}")
        assert mine.status_code == 200
        assert mine.json()["message_count"] == 2
        assert mine.json()["title"] != "Stolen"
    finally:
        await other.aclose()


@pytest.mark.asyncio
async def test_search_rename_pin_and_clear_all_stay_on_my_chats(
    auth_client: AsyncClient, app: FastAPI, container
):
    container.llm = RecordingLlm()
    thread_id = await _library_thread(auth_client)
    await auth_client.post(
        f"/api/v1/chat/threads/{thread_id}/messages",
        json={"content": "What is LoRA?"},
        headers=HEADERS,
    )
    other = await _second_user(app)
    try:
        other_thread = (
            await other.post("/api/v1/chat/threads", json={"mode": "library"}, headers=HEADERS)
        ).json()["id"]
        await other.post(
            f"/api/v1/chat/threads/{other_thread}/messages",
            json={"content": "What is LoRA too?"},
            headers=HEADERS,
        )
        found = await auth_client.get("/api/v1/chat/threads", params={"q": "LoRA"})
        ids = [t["id"] for t in found.json()["threads"]]
        assert thread_id in ids
        assert other_thread not in ids

        renamed = await auth_client.patch(
            f"/api/v1/chat/threads/{thread_id}",
            json={"title": "Adapters", "pinned": True},
            headers=HEADERS,
        )
        assert renamed.status_code == 200
        assert renamed.json()["title"] == "Adapters"
        assert renamed.json()["pinned"] is True

        cleared = await auth_client.delete("/api/v1/chat/threads", headers=HEADERS)
        assert cleared.status_code == 200
        assert (await auth_client.get("/api/v1/chat/threads")).json()["threads"] == []
        still = await other.get(f"/api/v1/chat/threads/{other_thread}")
        assert still.status_code == 200
    finally:
        await other.aclose()


@pytest.mark.asyncio
async def test_list_pages_newest_first(auth_client: AsyncClient, container):
    container.llm = RecordingLlm()
    first = await _library_thread(auth_client)
    await auth_client.post(
        f"/api/v1/chat/threads/{first}/messages",
        json={"content": "First chat"},
        headers=HEADERS,
    )
    second = await _library_thread(auth_client)
    await auth_client.post(
        f"/api/v1/chat/threads/{second}/messages",
        json={"content": "Second chat"},
        headers=HEADERS,
    )
    listed = await auth_client.get("/api/v1/chat/threads", params={"limit": 1})
    assert listed.json()["threads"][0]["id"] == second
    assert listed.json()["next_cursor"]
    page2 = await auth_client.get(
        "/api/v1/chat/threads",
        params={"limit": 1, "cursor": listed.json()["next_cursor"]},
    )
    assert page2.json()["threads"][0]["id"] == first


@pytest.mark.asyncio
async def test_get_thread_pages_older_turns(auth_client: AsyncClient, container):
    container.llm = RecordingLlm()
    container.chat_limiter = SlidingWindowRateLimiter([(100, 60)])
    thread_id = await _library_thread(auth_client)
    for i in range(4):
        await auth_client.post(
            f"/api/v1/chat/threads/{thread_id}/messages",
            json={"content": f"Question {i}?"},
            headers=HEADERS,
        )
    latest = (
        await auth_client.get(f"/api/v1/chat/threads/{thread_id}", params={"limit": 2})
    ).json()
    assert [t["seq"] for t in latest["turns"]] == [3, 4]
    assert latest["has_more"] is True
    older = (
        await auth_client.get(
            f"/api/v1/chat/threads/{thread_id}",
            params={"limit": 2, "before": latest["next_before"]},
        )
    ).json()
    assert [t["seq"] for t in older["turns"]] == [1, 2]


@pytest.mark.asyncio
async def test_delete_removes_the_thread_and_turns(auth_client: AsyncClient, container):
    container.llm = RecordingLlm()
    thread_id = await _library_thread(auth_client)
    await auth_client.post(
        f"/api/v1/chat/threads/{thread_id}/messages",
        json={"content": "What is LoRA?"},
        headers=HEADERS,
    )
    deleted = await auth_client.delete(f"/api/v1/chat/threads/{thread_id}", headers=HEADERS)
    assert deleted.status_code == 200
    assert (await auth_client.get(f"/api/v1/chat/threads/{thread_id}")).status_code == 404


@pytest.mark.asyncio
async def test_legacy_chat_ignores_client_history(auth_client: AsyncClient, container):
    llm = RecordingLlm()
    container.llm = llm
    first = await auth_client.post(
        "/api/v1/chat",
        json={"messages": [{"role": "user", "content": "What is RAG?"}]},
        headers=HEADERS,
    )
    assert first.status_code == 200
    second = await auth_client.post(
        "/api/v1/chat",
        json={
            "messages": [
                {"role": "user", "content": "invented earlier turn"},
                {"role": "assistant", "content": "invented answer"},
                {"role": "user", "content": "And embeddings?"},
            ]
        },
        headers=HEADERS,
    )
    assert second.status_code == 200
    assert [m.content for m in llm.calls[1]] == [
        "What is RAG?",
        "Saved answer.",
        "And embeddings?",
    ]


@pytest.mark.asyncio
async def test_summary_runs_after_a_long_thread_and_the_next_prompt_uses_it(
    auth_client: AsyncClient, container
):
    llm = RecordingLlm("<scope>in</scope>\n" + ("adapter " * 180))
    container.llm = llm
    container.chat_limiter = SlidingWindowRateLimiter([(100, 60)])
    thread_id = await _library_thread(auth_client)
    for i in range(12):
        response = await auth_client.post(
            f"/api/v1/chat/threads/{thread_id}/messages",
            json={"content": f"Question {i} about LoRA?"},
            headers=HEADERS,
        )
        assert response.status_code == 200
    if container.chat_jobs:
        await __import__("asyncio").gather(*list(container.chat_jobs), return_exceptions=True)
    me = (await auth_client.get("/api/v1/me")).json()
    stored = await container.chat_thread_store.get(thread_id, me["id"])
    assert stored is not None
    assert stored.summary
    assert stored.summary_through_seq >= 4
    await auth_client.post(
        f"/api/v1/chat/threads/{thread_id}/messages",
        json={"content": "What did we start with?"},
        headers=HEADERS,
    )
    joined = " ".join(m.content for m in llm.calls[-1])
    assert "Conversation summary so far" in joined


@pytest.mark.asyncio
async def test_in_memory_turns_keep_order_and_reject_duplicate_seq():
    from app.adapters.persistence.chats import DuplicateTurnError, InMemoryChatTurnRepository
    from app.domain.chat import ChatTurnRecord

    repo = InMemoryChatTurnRepository()
    first = ChatTurnRecord(
        id="",
        thread_id="t1",
        user_id="u1",
        seq=1,
        client_id="a",
        question="Q1",
        answer="A1",
    )
    await repo.append(first)
    with pytest.raises(DuplicateTurnError):
        await repo.append(
            ChatTurnRecord(
                id="",
                thread_id="t1",
                user_id="u1",
                seq=1,
                client_id="b",
                question="Q1b",
                answer="A1b",
            )
        )
    rows = await repo.list_for_thread("t1", "u1")
    assert [t.seq for t in rows] == [1]


async def test_generation_lease_is_owner_scoped_and_fenced(container):
    repo = container.chat_thread_store
    thread = await container.chat_threads().create_thread("alice", "library")
    assert not await repo.claim(thread.id, "bob", "bad", "1", "hello")
    assert await repo.claim(thread.id, "alice", "first", "1", "hello")
    await repo.release(thread.id, "alice", "wrong")
    assert not await repo.claim(thread.id, "alice", "second", "2", "hello")
    await repo.release(thread.id, "alice", "first")
    assert await repo.claim(thread.id, "alice", "second", "2", "hello")
