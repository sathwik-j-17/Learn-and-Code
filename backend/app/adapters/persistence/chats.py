"""Chat thread and turn persistence (Mongo + in-memory)."""

import re
from collections.abc import Sequence
from datetime import datetime, timedelta
from uuid import uuid4

from beanie import PydanticObjectId
from bson.errors import InvalidId
from pymongo.errors import DuplicateKeyError

from app.adapters.persistence.documents import ChatThreadDocument, ChatTurnDocument
from app.adapters.persistence.mappers import aware_utc
from app.domain.chat import (
    ChatSourceRecord,
    ChatThread,
    ChatThreadMode,
    ChatTurnRecord,
)
from app.domain.entities import utc_now

_OBJECT_ID_ERRORS = (InvalidId, ValueError, TypeError)


class DuplicateItemThreadError(Exception):
    """A post or paper thread already exists for this user and item."""


class DuplicateTurnError(Exception):
    """This thread already stored a turn with the same seq or client id."""


def _sources_from(raw: list[dict] | None) -> list[ChatSourceRecord]:
    records: list[ChatSourceRecord] = []
    for item in raw or []:
        records.append(
            ChatSourceRecord(
                n=int(item.get("n", 0)),
                item_id=str(item.get("item_id", "")),
                title=str(item.get("title", "")),
                url=str(item.get("url", "")),
                source_name=str(item.get("source_name", "")),
            )
        )
    return records


def _sources_to(sources: list[ChatSourceRecord]) -> list[dict]:
    return [
        {
            "n": s.n,
            "item_id": s.item_id,
            "title": s.title,
            "url": s.url,
            "source_name": s.source_name,
        }
        for s in sources
    ]


def _thread_from_doc(doc: ChatThreadDocument) -> ChatThread:
    last_seq = int(getattr(doc, "last_seq", 0) or 0)
    return ChatThread(
        id=str(doc.id),
        user_id=doc.user_id,
        mode=ChatThreadMode(doc.mode),
        item_id=doc.item_id or "",
        item_title=getattr(doc, "item_title", "") or "",
        concept=doc.concept or "",
        title=doc.title or "",
        pinned=bool(getattr(doc, "pinned", False)),
        last_seq=last_seq,
        summary=getattr(doc, "summary", "") or "",
        summary_through_seq=int(getattr(doc, "summary_through_seq", 0) or 0),
        created_at=aware_utc(doc.created_at),
        updated_at=aware_utc(doc.updated_at),
        message_count=last_seq * 2,
    )


def _turn_from_doc(doc: ChatTurnDocument) -> ChatTurnRecord:
    return ChatTurnRecord(
        id=str(doc.id),
        thread_id=doc.thread_id,
        user_id=doc.user_id,
        seq=doc.seq,
        client_id=doc.client_id,
        question=doc.question,
        answer=doc.answer,
        sources=_sources_from(doc.sources),
        follow_ups=list(doc.follow_ups or []),
        scope=doc.scope or "in",
        model=doc.model or "",
        input_tokens=int(doc.input_tokens or 0),
        output_tokens=int(doc.output_tokens or 0),
        created_at=aware_utc(doc.created_at),
    )


def _parse_id(value: str) -> PydanticObjectId | None:
    try:
        return PydanticObjectId(value)
    except _OBJECT_ID_ERRORS:
        return None


def encode_cursor(thread: ChatThread) -> str:
    return (
        f"{int(thread.pinned)}|{thread.updated_at.isoformat()}|"
        f"{thread.created_at.isoformat()}|{thread.id}"
    )


def decode_cursor(cursor: str) -> tuple[bool, datetime, datetime, str] | None:
    parts = cursor.split("|", 3)
    if len(parts) != 4:
        return None
    try:
        pinned = bool(int(parts[0]))
        updated = datetime.fromisoformat(parts[1])
        created = datetime.fromisoformat(parts[2])
    except ValueError:
        return None
    return pinned, aware_utc(updated), aware_utc(created), parts[3]


def _after_cursor(thread: ChatThread, cursor: str | None) -> bool:
    if not cursor:
        return True
    decoded = decode_cursor(cursor)
    if decoded is None:
        return True
    pinned, updated, created, thread_id = decoded
    left = (thread.pinned, thread.updated_at, thread.created_at, thread.id)
    right = (pinned, updated, created, thread_id)
    return left < right


class MongoChatThreadRepository:
    async def claim(
        self, thread_id: str, user_id: str, lease: str, client_id: str, question: str
    ) -> bool:
        now = utc_now()
        result = await ChatThreadDocument.get_pymongo_collection().update_one(
            {
                "_id": _parse_id(thread_id),
                "user_id": user_id,
                "$or": [{"pending": {"$exists": False}}, {"pending.until": {"$lte": now}}],
            },
            {
                "$set": {
                    "pending": {
                        "lease": lease,
                        "client_id": client_id,
                        "question": question,
                        "until": now + timedelta(minutes=5),
                    }
                }
            },
        )
        return result.matched_count == 1

    async def release(self, thread_id: str, user_id: str, lease: str) -> None:
        await ChatThreadDocument.get_pymongo_collection().update_one(
            {"_id": _parse_id(thread_id), "user_id": user_id, "pending.lease": lease},
            {"$unset": {"pending": ""}},
        )

    async def create(self, thread: ChatThread) -> ChatThread:
        doc = ChatThreadDocument(
            user_id=thread.user_id,
            mode=thread.mode.value,
            item_id=thread.item_id,
            item_title=thread.item_title,
            concept=thread.concept,
            title=thread.title,
            pinned=thread.pinned,
            last_seq=thread.last_seq,
            summary=thread.summary,
            summary_through_seq=thread.summary_through_seq,
            created_at=thread.created_at,
            updated_at=thread.updated_at,
            message_count=thread.message_count,
        )
        try:
            await doc.insert()
        except DuplicateKeyError as exc:
            raise DuplicateItemThreadError from exc
        return _thread_from_doc(doc)

    async def get(self, thread_id: str, user_id: str) -> ChatThread | None:
        object_id = _parse_id(thread_id)
        if object_id is None:
            return None
        doc = await ChatThreadDocument.get(object_id)
        if doc is None or doc.user_id != user_id:
            return None
        return _thread_from_doc(doc)

    async def list_for_user(
        self,
        user_id: str,
        *,
        mode: str | None = None,
        item_id: str | None = None,
        thread_ids: Sequence[str] | None = None,
        title_query: str = "",
        hide_empty: bool = True,
        limit: int = 30,
        cursor: str | None = None,
    ) -> tuple[Sequence[ChatThread], str | None]:
        query: dict = {"user_id": user_id}
        if mode:
            query["mode"] = mode
        if item_id:
            query["item_id"] = item_id
        if hide_empty:
            query["last_seq"] = {"$gt": 0}
        if thread_ids is not None:
            object_ids = [oid for oid in (_parse_id(i) for i in thread_ids) if oid]
            options = [{"_id": {"$in": object_ids}}]
            if title_query:
                pattern = {"$regex": re.escape(title_query), "$options": "i"}
                options.extend([{"title": pattern}, {"item_title": pattern}])
            query["$and"] = [{"$or": options}]
        decoded = decode_cursor(cursor) if cursor else None
        if decoded:
            pinned, updated, created, previous = decoded
            oid = _parse_id(previous)
            if oid is None:
                return [], None
            query["$or"] = [
                {"pinned": {"$lt": pinned}},
                {"pinned": pinned, "updated_at": {"$lt": updated}},
                {"pinned": pinned, "updated_at": updated, "created_at": {"$lt": created}},
                {
                    "pinned": pinned,
                    "updated_at": updated,
                    "created_at": created,
                    "_id": {"$lt": oid},
                },
            ]
        docs = (
            await ChatThreadDocument.find(query)
            .sort([("pinned", -1), ("updated_at", -1), ("created_at", -1), ("_id", -1)])
            .limit(limit + 1)
            .to_list()
        )
        threads = [_thread_from_doc(doc) for doc in docs]
        page = threads[:limit]
        next_cursor = encode_cursor(page[-1]) if len(threads) > limit else None
        return page, next_cursor

    async def find_item_thread(self, user_id: str, mode: str, item_id: str) -> ChatThread | None:
        doc = await ChatThreadDocument.find_one(
            ChatThreadDocument.user_id == user_id,
            ChatThreadDocument.mode == mode,
            ChatThreadDocument.item_id == item_id,
        )
        return _thread_from_doc(doc) if doc is not None else None

    async def record_turn(
        self,
        thread_id: str,
        user_id: str,
        *,
        seq: int,
        title_if_empty: str,
        updated_at: datetime,
    ) -> ChatThread | None:
        object_id = _parse_id(thread_id)
        if object_id is None:
            return None
        collection = ChatThreadDocument.get_pymongo_collection()
        await collection.update_one(
            {"_id": object_id, "user_id": user_id},
            {
                "$max": {"last_seq": seq, "message_count": seq * 2},
                "$set": {"updated_at": updated_at},
            },
        )
        if title_if_empty:
            await collection.update_one(
                {
                    "_id": object_id,
                    "user_id": user_id,
                    "$or": [{"title": ""}, {"title": {"$exists": False}}],
                },
                {"$set": {"title": title_if_empty}},
            )
        return await self.get(thread_id, user_id)

    async def patch(
        self,
        thread_id: str,
        user_id: str,
        *,
        title: str | None = None,
        pinned: bool | None = None,
    ) -> ChatThread | None:
        object_id = _parse_id(thread_id)
        if object_id is None:
            return None
        updates: dict = {}
        if title is not None:
            updates["title"] = title
        if pinned is not None:
            updates["pinned"] = pinned
        if updates:
            await ChatThreadDocument.get_pymongo_collection().update_one(
                {"_id": object_id, "user_id": user_id},
                {"$set": updates},
            )
        return await self.get(thread_id, user_id)

    async def save_summary(
        self, thread_id: str, user_id: str, summary: str, through_seq: int
    ) -> None:
        object_id = _parse_id(thread_id)
        if object_id is None:
            return
        await ChatThreadDocument.get_pymongo_collection().update_one(
            {"_id": object_id, "user_id": user_id, "summary_through_seq": {"$lt": through_seq}},
            {"$set": {"summary": summary, "summary_through_seq": through_seq}},
        )

    async def delete(self, thread_id: str, user_id: str) -> bool:
        object_id = _parse_id(thread_id)
        if object_id is None:
            return False
        doc = await ChatThreadDocument.get(object_id)
        if doc is None or doc.user_id != user_id:
            return False
        await doc.delete()
        return True

    async def delete_all_for_user(self, user_id: str) -> list[str]:
        docs = await ChatThreadDocument.find(ChatThreadDocument.user_id == user_id).to_list()
        ids = [str(doc.id) for doc in docs]
        if ids:
            await ChatThreadDocument.find(ChatThreadDocument.user_id == user_id).delete()
        return ids


class MongoChatTurnRepository:
    async def append(self, turn: ChatTurnRecord) -> ChatTurnRecord:
        doc = ChatTurnDocument(
            thread_id=turn.thread_id,
            user_id=turn.user_id,
            seq=turn.seq,
            client_id=turn.client_id,
            question=turn.question,
            answer=turn.answer,
            sources=_sources_to(turn.sources),
            follow_ups=list(turn.follow_ups),
            scope=turn.scope,
            model=turn.model,
            input_tokens=turn.input_tokens,
            output_tokens=turn.output_tokens,
            created_at=turn.created_at,
        )
        try:
            await doc.insert()
        except DuplicateKeyError as exc:
            raise DuplicateTurnError from exc
        return _turn_from_doc(doc)

    async def find_by_client_id(
        self, thread_id: str, user_id: str, client_id: str
    ) -> ChatTurnRecord | None:
        doc = await ChatTurnDocument.find_one(
            ChatTurnDocument.thread_id == thread_id,
            ChatTurnDocument.user_id == user_id,
            ChatTurnDocument.client_id == client_id,
        )
        return _turn_from_doc(doc) if doc is not None else None

    async def list_for_thread(
        self,
        thread_id: str,
        user_id: str,
        *,
        before_seq: int | None = None,
        after_seq: int | None = None,
        limit: int | None = None,
    ) -> Sequence[ChatTurnRecord]:
        query: dict = {"thread_id": thread_id, "user_id": user_id}
        seq_filter: dict = {}
        if before_seq is not None:
            seq_filter["$lt"] = before_seq
        if after_seq is not None:
            seq_filter["$gt"] = after_seq
        if seq_filter:
            query["seq"] = seq_filter
        finder = ChatTurnDocument.find(query)
        if limit is not None and after_seq is not None:
            docs = await finder.sort(+ChatTurnDocument.seq).limit(limit).to_list()
        elif limit is not None:
            # Newest page first, then reverse so the UI still reads oldest to newest.
            docs = await finder.sort(-ChatTurnDocument.seq).limit(limit).to_list()
            docs.reverse()
        else:
            docs = await finder.sort(+ChatTurnDocument.seq).to_list()
        return [_turn_from_doc(doc) for doc in docs]

    async def search_thread_ids(self, user_id: str, query: str) -> Sequence[str]:
        text = query.strip()
        if not text:
            return []
        pipeline = [
            {"$match": {"user_id": user_id, "$text": {"$search": text}}},
            {"$group": {"_id": "$thread_id"}},
        ]
        rows = await ChatTurnDocument.aggregate(pipeline).to_list()
        return [row["_id"] for row in rows]

    async def delete_for_thread(self, thread_id: str, user_id: str) -> None:
        await ChatTurnDocument.find(
            ChatTurnDocument.thread_id == thread_id,
            ChatTurnDocument.user_id == user_id,
        ).delete()

    async def delete_for_user(self, user_id: str) -> None:
        await ChatTurnDocument.find(ChatTurnDocument.user_id == user_id).delete()


class InMemoryChatThreadRepository:
    def __init__(self) -> None:
        self._threads: dict[str, ChatThread] = {}
        self._leases: dict[tuple[str, str], str] = {}

    async def claim(
        self, thread_id: str, user_id: str, lease: str, client_id: str, question: str
    ) -> bool:
        key = (thread_id, user_id)
        if key in self._leases or not await self.get(thread_id, user_id):
            return False
        self._leases[key] = lease
        return True

    async def release(self, thread_id: str, user_id: str, lease: str) -> None:
        key = (thread_id, user_id)
        if self._leases.get(key) == lease:
            del self._leases[key]

    async def create(self, thread: ChatThread) -> ChatThread:
        if thread.mode.value in {"post", "paper"} and thread.item_id:
            existing = await self.find_item_thread(
                thread.user_id, thread.mode.value, thread.item_id
            )
            if existing is not None:
                raise DuplicateItemThreadError
        # Match Mongo ordering when two threads share a timestamp.
        thread_id = thread.id or str(PydanticObjectId())
        stored = ChatThread(
            id=thread_id,
            user_id=thread.user_id,
            mode=thread.mode,
            item_id=thread.item_id,
            item_title=thread.item_title,
            concept=thread.concept,
            title=thread.title,
            pinned=thread.pinned,
            last_seq=thread.last_seq,
            summary=thread.summary,
            summary_through_seq=thread.summary_through_seq,
            created_at=thread.created_at,
            updated_at=thread.updated_at,
            message_count=thread.last_seq * 2,
        )
        self._threads[thread_id] = stored
        return stored

    async def get(self, thread_id: str, user_id: str) -> ChatThread | None:
        thread = self._threads.get(thread_id)
        if thread is None or thread.user_id != user_id:
            return None
        return thread

    async def list_for_user(
        self,
        user_id: str,
        *,
        mode: str | None = None,
        item_id: str | None = None,
        thread_ids: Sequence[str] | None = None,
        title_query: str = "",
        hide_empty: bool = True,
        limit: int = 30,
        cursor: str | None = None,
    ) -> tuple[Sequence[ChatThread], str | None]:
        rows = [t for t in self._threads.values() if t.user_id == user_id]
        if mode:
            rows = [t for t in rows if t.mode.value == mode]
        if item_id:
            rows = [t for t in rows if t.item_id == item_id]
        if hide_empty:
            rows = [t for t in rows if t.last_seq > 0]
        if thread_ids is not None:
            allowed = set(thread_ids)
            needle = title_query.casefold()
            rows = [
                t
                for t in rows
                if t.id in allowed or (needle and needle in f"{t.title} {t.item_title}".casefold())
            ]
        rows.sort(key=lambda t: (t.pinned, t.updated_at, t.created_at, t.id), reverse=True)
        if cursor:
            rows = [t for t in rows if _after_cursor(t, cursor)]
        page = rows[:limit]
        next_cursor = encode_cursor(page[-1]) if len(rows) > limit else None
        return page, next_cursor

    async def find_item_thread(self, user_id: str, mode: str, item_id: str) -> ChatThread | None:
        for thread in self._threads.values():
            if (
                thread.user_id == user_id
                and thread.mode.value == mode
                and thread.item_id == item_id
            ):
                return thread
        return None

    async def record_turn(
        self,
        thread_id: str,
        user_id: str,
        *,
        seq: int,
        title_if_empty: str,
        updated_at: datetime,
    ) -> ChatThread | None:
        stored = self._threads.get(thread_id)
        if stored is None or stored.user_id != user_id:
            return None
        stored.last_seq = max(stored.last_seq, seq)
        stored.message_count = stored.last_seq * 2
        stored.updated_at = updated_at
        if title_if_empty and not stored.title:
            stored.title = title_if_empty
        return stored

    async def patch(
        self,
        thread_id: str,
        user_id: str,
        *,
        title: str | None = None,
        pinned: bool | None = None,
    ) -> ChatThread | None:
        stored = self._threads.get(thread_id)
        if stored is None or stored.user_id != user_id:
            return None
        if title is not None:
            stored.title = title
        if pinned is not None:
            stored.pinned = pinned
        return stored

    async def save_summary(
        self, thread_id: str, user_id: str, summary: str, through_seq: int
    ) -> None:
        stored = self._threads.get(thread_id)
        if stored is None or stored.user_id != user_id:
            return
        if through_seq > stored.summary_through_seq:
            stored.summary = summary
            stored.summary_through_seq = through_seq

    async def delete(self, thread_id: str, user_id: str) -> bool:
        thread = self._threads.get(thread_id)
        if thread is None or thread.user_id != user_id:
            return False
        del self._threads[thread_id]
        return True

    async def delete_all_for_user(self, user_id: str) -> list[str]:
        ids = [t.id for t in self._threads.values() if t.user_id == user_id]
        for thread_id in ids:
            del self._threads[thread_id]
        return ids


class InMemoryChatTurnRepository:
    def __init__(self) -> None:
        self._turns: list[ChatTurnRecord] = []

    async def append(self, turn: ChatTurnRecord) -> ChatTurnRecord:
        for existing in self._turns:
            if existing.thread_id == turn.thread_id and (
                existing.seq == turn.seq or existing.client_id == turn.client_id
            ):
                raise DuplicateTurnError
        stored = ChatTurnRecord(
            id=turn.id or str(uuid4()),
            thread_id=turn.thread_id,
            user_id=turn.user_id,
            seq=turn.seq,
            client_id=turn.client_id,
            question=turn.question,
            answer=turn.answer,
            sources=list(turn.sources),
            follow_ups=list(turn.follow_ups),
            scope=turn.scope,
            model=turn.model,
            input_tokens=turn.input_tokens,
            output_tokens=turn.output_tokens,
            created_at=turn.created_at,
        )
        self._turns.append(stored)
        return stored

    async def find_by_client_id(
        self, thread_id: str, user_id: str, client_id: str
    ) -> ChatTurnRecord | None:
        for turn in self._turns:
            if (
                turn.thread_id == thread_id
                and turn.user_id == user_id
                and turn.client_id == client_id
            ):
                return turn
        return None

    async def list_for_thread(
        self,
        thread_id: str,
        user_id: str,
        *,
        before_seq: int | None = None,
        after_seq: int | None = None,
        limit: int | None = None,
    ) -> Sequence[ChatTurnRecord]:
        rows = [t for t in self._turns if t.thread_id == thread_id and t.user_id == user_id]
        if before_seq is not None:
            rows = [t for t in rows if t.seq < before_seq]
        if after_seq is not None:
            rows = [t for t in rows if t.seq > after_seq]
        rows.sort(key=lambda t: t.seq)
        if limit is not None:
            rows = rows[:limit] if after_seq is not None else rows[-limit:]
        return rows

    async def search_thread_ids(self, user_id: str, query: str) -> Sequence[str]:
        needle = query.strip().lower()
        if not needle:
            return []
        seen: list[str] = []
        for turn in self._turns:
            if turn.user_id != user_id:
                continue
            hay = f"{turn.question} {turn.answer}".lower()
            if needle in hay and turn.thread_id not in seen:
                seen.append(turn.thread_id)
        return seen

    async def delete_for_thread(self, thread_id: str, user_id: str) -> None:
        self._turns = [
            t for t in self._turns if not (t.thread_id == thread_id and t.user_id == user_id)
        ]

    async def delete_for_user(self, user_id: str) -> None:
        self._turns = [t for t in self._turns if t.user_id != user_id]
