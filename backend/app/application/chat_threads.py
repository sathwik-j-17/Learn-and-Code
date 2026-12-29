"""Server-owned chat threads: list, create, load, append a turn, delete."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Sequence
from dataclasses import dataclass
from uuid import uuid4

from app.adapters.persistence.chats import DuplicateItemThreadError, DuplicateTurnError
from app.application.ask_concept import ConceptChat
from app.application.chat import (
    ChatGenerationError,
    ChatOutcome,
    ChatSource,
    ChatWithItem,
    StudyChat,
)
from app.application.chat_context import (
    SUMMARY_BATCH,
    build_dialogue,
    library_retrieval_query,
    split_for_prompt,
    summary_prompt,
    turns_ready_to_summarise,
    usable_turns,
)
from app.application.dto import ItemNotFoundError
from app.domain.chat import (
    ITEM_THREAD_MODES,
    ChatSourceRecord,
    ChatThread,
    ChatThreadMode,
    ChatTurnRecord,
    clean_title,
    thread_title,
)
from app.domain.entities import ChatMessage, ChatReply, utc_now
from app.domain.enums import ItemKind, kind_for
from app.domain.errors import LlmBudgetExceededError
from app.domain.ports import ChatThreadRepository, ChatTurnRepository, LlmClient, RawItemRepository

logger = logging.getLogger(__name__)

PAGE_SIZE = 30
CONTEXT_TURN_LIMIT = 24
BUDGET_SKIP_FRACTION = 0.15


class ChatThreadNotFoundError(LookupError):
    """Unknown thread, or the caller does not own it."""


class ChatThreadModeError(ValueError):
    """The requested thread mode cannot be opened this way."""


class ChatThreadBusyError(RuntimeError):
    """This thread is already generating an answer."""


@dataclass
class ChatThreadDetail:
    thread: ChatThread
    turns: list[ChatTurnRecord]
    has_more: bool = False
    next_before: int | None = None


@dataclass
class ChatTurnResult:
    thread: ChatThread
    outcome: ChatOutcome
    turn: ChatTurnRecord


def turn_as_outcome(turn: ChatTurnRecord) -> ChatOutcome:
    return ChatOutcome(
        reply=ChatReply(content=turn.answer, model=turn.model),
        context_chunks=0,
        follow_ups=list(turn.follow_ups),
        scope=turn.scope,
        sources=[
            ChatSource(
                n=s.n,
                item_id=s.item_id,
                title=s.title,
                url=s.url,
                source_name=s.source_name,
            )
            for s in turn.sources
        ],
    )


class ChatThreads:
    def __init__(
        self,
        threads: ChatThreadRepository,
        turns: ChatTurnRepository,
        raw_items: RawItemRepository,
        chat_with_item: ChatWithItem,
        study_chat: StudyChat,
        llm: LlmClient | None = None,
        jobs: set[asyncio.Task] | None = None,
        concept_chat: ConceptChat | None = None,
    ) -> None:
        self._concept_chat = concept_chat
        self._threads = threads
        self._turns = turns
        self._raw_items = raw_items
        self._chat_with_item = chat_with_item
        self._study_chat = study_chat
        self._llm = llm
        self._jobs = jobs if jobs is not None else set()

    async def list_threads(
        self,
        user_id: str,
        *,
        mode: str | None = None,
        item_id: str | None = None,
        query: str | None = None,
        limit: int = 30,
        cursor: str | None = None,
        hide_empty: bool = True,
    ) -> tuple[Sequence[ChatThread], str | None]:
        thread_ids = None
        if query and query.strip():
            thread_ids = list(await self._turns.search_thread_ids(user_id, query))
        return await self._threads.list_for_user(
            user_id,
            mode=mode,
            item_id=item_id,
            thread_ids=thread_ids,
            title_query=(query or "").strip(),
            hide_empty=hide_empty,
            limit=limit,
            cursor=cursor,
        )

    async def get_thread(
        self,
        user_id: str,
        thread_id: str,
        *,
        before_seq: int | None = None,
        limit: int = PAGE_SIZE,
    ) -> ChatThreadDetail:
        thread = await self._owned(user_id, thread_id)
        turns = list(
            await self._turns.list_for_thread(
                thread.id, user_id, before_seq=before_seq, limit=limit
            )
        )
        has_more = bool(turns) and turns[0].seq > 1
        return ChatThreadDetail(
            thread=thread,
            turns=turns,
            has_more=has_more,
            next_before=turns[0].seq if has_more else None,
        )

    async def create_thread(
        self,
        user_id: str,
        mode: str,
        item_id: str | None = None,
    ) -> ChatThread:
        try:
            thread_mode = ChatThreadMode(mode)
        except ValueError as exc:
            raise ChatThreadModeError(mode) from exc
        if thread_mode is ChatThreadMode.LIBRARY:
            return await self._threads.create(
                ChatThread(id="", user_id=user_id, mode=ChatThreadMode.LIBRARY)
            )
        if thread_mode not in ITEM_THREAD_MODES:
            raise ChatThreadModeError(thread_mode.value)
        if not item_id:
            raise ChatThreadModeError(f"{thread_mode.value} threads need an item_id")
        raw = await self._raw_items.get(item_id)
        if raw is None:
            raise ItemNotFoundError(item_id)
        if thread_mode is ChatThreadMode.PAPER and kind_for(raw.source_type) != ItemKind.PAPER:
            raise ChatThreadModeError("paper threads need a paper item")
        return await self._find_or_create_item(
            user_id, thread_mode, item_id, item_title=raw.title
        )

    async def start_concept_thread(
        self, user_id: str, concept: str, outcome: ChatOutcome
    ) -> ChatThread:
        """A new concept thread whose first turn is the concept and its definition."""
        thread = await self._threads.create(
            ChatThread(
                id="",
                user_id=user_id,
                mode=ChatThreadMode.CONCEPT,
                concept=concept,
                title=thread_title(concept),
            )
        )
        await self._persist_turn(thread, user_id, concept, str(uuid4()), outcome)
        return await self._threads.get(thread.id, user_id) or thread

    async def find_or_create_for_ask(
        self, user_id: str, item_id: str | None
    ) -> ChatThread:
        """Legacy wrappers: one post thread per item, or the latest library thread."""
        if item_id is not None:
            return await self.create_thread(user_id, ChatThreadMode.POST.value, item_id)
        existing, _ = await self._threads.list_for_user(
            user_id, mode=ChatThreadMode.LIBRARY.value, hide_empty=False, limit=1
        )
        if existing:
            return existing[0]
        return await self.create_thread(user_id, ChatThreadMode.LIBRARY.value)

    async def append_and_generate(
        self,
        user_id: str,
        thread_id: str,
        content: str,
        client_id: str | None = None,
    ) -> ChatTurnResult:
        question = content.strip()
        if not question:
            raise ValueError("The question is empty")
        thread = await self._owned(user_id, thread_id)
        token = (client_id or "").strip() or str(uuid4())
        existing = await self._turns.find_by_client_id(thread.id, user_id, token)
        if existing is not None:
            return ChatTurnResult(
                thread=thread, outcome=turn_as_outcome(existing), turn=existing
            )
        lease = str(uuid4())
        if not await self._threads.claim(thread.id, user_id, lease, token, question):
            raise ChatThreadBusyError(thread.id)
        try:
            thread = await self._owned(user_id, thread_id)
            # Another worker could have finished between the optimistic lookup and claim.
            existing = await self._turns.find_by_client_id(thread.id, user_id, token)
            if existing is not None:
                return ChatTurnResult(
                    thread=thread, outcome=turn_as_outcome(existing), turn=existing
                )
            return await asyncio.wait_for(
                self._generate(thread, user_id, question, token), timeout=270)
        except asyncio.TimeoutError as exc:
            raise ChatGenerationError("Generation timed out") from exc
        finally:
            await self._threads.release(thread.id, user_id, lease)

    async def patch_thread(
        self,
        user_id: str,
        thread_id: str,
        *,
        title: str | None = None,
        pinned: bool | None = None,
    ) -> ChatThread:
        await self._owned(user_id, thread_id)
        cleaned = clean_title(title) if title is not None else None
        updated = await self._threads.patch(
            thread_id, user_id, title=cleaned, pinned=pinned
        )
        if updated is None:
            raise ChatThreadNotFoundError(thread_id)
        return updated

    async def delete_thread(self, user_id: str, thread_id: str) -> None:
        thread = await self._owned(user_id, thread_id)
        await self._turns.delete_for_thread(thread.id, user_id)
        await self._threads.delete(thread.id, user_id)

    async def delete_all(self, user_id: str) -> None:
        await self._turns.delete_for_user(user_id)
        await self._threads.delete_all_for_user(user_id)

    async def _generate(
        self, thread: ChatThread, user_id: str, question: str, client_id: str
    ) -> ChatTurnResult:
        prior = list(
            await self._turns.list_for_thread(
                thread.id, user_id, limit=CONTEXT_TURN_LIMIT
            )
        )
        leftover, recent = split_for_prompt(prior, thread.summary_through_seq)
        history = build_dialogue(
            summary=thread.summary,
            leftover=leftover,
            recent=recent,
            question=question,
        )
        previous = next(
            (turn.question for turn in reversed(usable_turns(prior))),
            None,
        )
        if thread.mode in ITEM_THREAD_MODES:
            if not thread.item_id:
                raise ItemNotFoundError(thread.item_id)
            outcome = await self._chat_with_item.execute(thread.item_id, history)
        elif thread.mode is ChatThreadMode.LIBRARY:
            outcome = await self._study_chat.execute(
                history,
                retrieval_query=library_retrieval_query(question, previous),
            )
        elif thread.mode is ChatThreadMode.CONCEPT and self._concept_chat is not None:
            concept = thread.concept or thread.title
            outcome = await self._concept_chat.follow_up(concept, history, previous)
        else:
            raise ChatThreadModeError(thread.mode.value)
        turn = await self._persist_turn(thread, user_id, question, client_id, outcome)
        stored = await self._threads.get(thread.id, user_id) or thread
        self._schedule_summary(stored, user_id)
        return ChatTurnResult(thread=stored, outcome=outcome, turn=turn)

    async def _owned(self, user_id: str, thread_id: str) -> ChatThread:
        thread = await self._threads.get(thread_id, user_id)
        if thread is None:
            raise ChatThreadNotFoundError(thread_id)
        return thread

    async def _find_or_create_item(
        self,
        user_id: str,
        mode: ChatThreadMode,
        item_id: str,
        item_title: str = "",
    ) -> ChatThread:
        # One conversation per reader and item: reuse a post or paper thread already there.
        others = [m for m in ITEM_THREAD_MODES if m is not mode]
        for candidate in (mode, *others):
            existing = await self._threads.find_item_thread(user_id, candidate.value, item_id)
            if existing is not None:
                return existing
        try:
            return await self._threads.create(
                ChatThread(
                    id="",
                    user_id=user_id,
                    mode=mode,
                    item_id=item_id,
                    item_title=item_title,
                )
            )
        except DuplicateItemThreadError:
            found = await self._threads.find_item_thread(user_id, mode.value, item_id)
            if found is None:
                raise
            return found

    async def _persist_turn(
        self,
        thread: ChatThread,
        user_id: str,
        question: str,
        client_id: str,
        outcome: ChatOutcome,
    ) -> ChatTurnRecord:
        usage = outcome.reply.usage
        fresh = await self._owned(user_id, thread.id)
        seq = fresh.last_seq + 1
        turn = ChatTurnRecord(
            id="",
            thread_id=thread.id,
            user_id=user_id,
            seq=seq,
            client_id=client_id,
            question=question,
            answer=outcome.reply.content,
            sources=[_source_record(s) for s in outcome.sources],
            follow_ups=list(outcome.follow_ups),
            scope=outcome.scope,
            model=outcome.reply.model,
            input_tokens=usage.input_tokens if usage else 0,
            output_tokens=usage.output_tokens if usage else 0,
            created_at=utc_now(),
        )
        try:
            stored = await self._turns.append(turn)
        except DuplicateTurnError:
            existing = await self._turns.find_by_client_id(thread.id, user_id, client_id)
            if existing is not None:
                return existing
            raise ChatThreadBusyError(thread.id) from None
        await self._threads.record_turn(
            thread.id,
            user_id,
            seq=stored.seq,
            title_if_empty=thread_title(question),
            updated_at=stored.created_at,
        )
        return stored

    def _schedule_summary(self, thread: ChatThread, user_id: str) -> None:
        if self._llm is None:
            return
        task = asyncio.create_task(self._maybe_summarise(thread.id, user_id))
        self._jobs.add(task)
        task.add_done_callback(self._jobs.discard)

    async def _maybe_summarise(self, thread_id: str, user_id: str) -> None:
        try:
            thread = await self._threads.get(thread_id, user_id)
            if thread is None or self._llm is None:
                return
            if thread.last_seq < SUMMARY_BATCH + 2:
                return
            if await self._budget_low():
                logger.info("chat_summary_skipped thread=%s reason=budget", thread_id)
                return
            turns = list(
                await self._turns.list_for_thread(
                    thread_id, user_id, after_seq=thread.summary_through_seq, limit=80
                )
            )
            batch = turns_ready_to_summarise(turns, thread.summary_through_seq)
            if not batch:
                return
            system, messages = summary_prompt(thread.summary, batch)
            reply = await self._summary_chat(system, messages)
            text = " ".join(reply.content.split())
            if not text:
                return
            await self._threads.save_summary(
                thread_id, user_id, text[:800], batch[-1].seq
            )
        except LlmBudgetExceededError:
            logger.info("chat_summary_skipped thread=%s reason=budget", thread_id)
        except Exception:
            logger.exception("chat_summary_failed thread=%s", thread_id)

    async def _summary_chat(
        self, system: str, messages: Sequence[ChatMessage]
    ) -> ChatReply:
        assert self._llm is not None
        return await self._llm.chat(system, messages)

    async def _budget_low(self) -> bool:
        budget = getattr(self._llm, "budget", None)
        if budget is None or getattr(budget, "cap", 0) <= 0:
            return False
        snap = await budget.snapshot()
        cap = int(snap.get("cap") or 0)
        used = int(snap.get("used") or 0)
        if cap <= 0:
            return False
        return (cap - used) / cap < BUDGET_SKIP_FRACTION


def _source_record(source: ChatSource) -> ChatSourceRecord:
    return ChatSourceRecord(
        n=source.n,
        item_id=source.item_id,
        title=source.title,
        url=source.url,
        source_name=source.source_name,
    )
