"""Per-user item state persistence (Mongo + in-memory)."""

from collections.abc import Sequence
from datetime import datetime
from uuid import uuid4

from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from app.adapters.persistence.documents import BookmarkDocument, ItemFeedbackDocument
from app.adapters.persistence.mappers import aware_utc
from app.domain.personal import Bookmark, ItemFeedback


def _bookmark_from_doc(doc: BookmarkDocument) -> Bookmark:
    return Bookmark(
        id=str(doc.id),
        user_id=doc.user_id,
        item_id=doc.item_id,
        created_at=aware_utc(doc.created_at),
    )


class MongoBookmarkRepository:
    async def add(self, user_id: str, item_id: str, created_at: datetime) -> Bookmark:
        key = {"user_id": user_id, "item_id": item_id}
        existing = await BookmarkDocument.find_one(key)
        if existing is not None:
            return _bookmark_from_doc(existing)
        doc = BookmarkDocument(user_id=user_id, item_id=item_id, created_at=created_at)
        try:
            await doc.insert()
        except DuplicateKeyError:
            existing = await BookmarkDocument.find_one(key)
            if existing is not None:
                return _bookmark_from_doc(existing)
            # The other request's row was deleted in between; store this one.
            doc = BookmarkDocument(user_id=user_id, item_id=item_id, created_at=created_at)
            await doc.insert()
        return _bookmark_from_doc(doc)

    async def list_for_user(self, user_id: str, limit: int) -> Sequence[Bookmark]:
        docs = (
            await BookmarkDocument.find({"user_id": user_id})
            .sort([("created_at", -1), ("_id", -1)])
            .limit(limit)
            .to_list()
        )
        return [_bookmark_from_doc(d) for d in docs]

    async def saved_ids(self, user_id: str, item_ids: Sequence[str]) -> set[str]:
        if not item_ids:
            return set()
        docs = await BookmarkDocument.find(
            {"user_id": user_id, "item_id": {"$in": list(item_ids)}}
        ).to_list()
        return {d.item_id for d in docs}

    async def delete(self, user_id: str, item_id: str) -> None:
        await BookmarkDocument.get_pymongo_collection().delete_one(
            {"user_id": user_id, "item_id": item_id}
        )


class InMemoryBookmarkRepository:
    def __init__(self) -> None:
        self._rows: dict[tuple[str, str], Bookmark] = {}

    async def add(self, user_id: str, item_id: str, created_at: datetime) -> Bookmark:
        key = (user_id, item_id)
        if key not in self._rows:
            self._rows[key] = Bookmark(str(uuid4()), user_id, item_id, created_at)
        return self._rows[key]

    async def list_for_user(self, user_id: str, limit: int) -> Sequence[Bookmark]:
        mine = [b for b in reversed(self._rows.values()) if b.user_id == user_id]
        mine.sort(key=lambda b: b.created_at, reverse=True)
        return mine[:limit]

    async def saved_ids(self, user_id: str, item_ids: Sequence[str]) -> set[str]:
        return {i for i in item_ids if (user_id, i) in self._rows}

    async def delete(self, user_id: str, item_id: str) -> None:
        self._rows.pop((user_id, item_id), None)


class MongoFeedbackRepository:
    async def set(
        self, user_id: str, item_id: str, value: int, updated_at: datetime
    ) -> ItemFeedback:
        collection = ItemFeedbackDocument.get_pymongo_collection()
        key = {"user_id": user_id, "item_id": item_id}
        update = {"$set": {"value": value, "updated_at": updated_at}}
        try:
            row = await collection.find_one_and_update(
                key, update, upsert=True, return_document=ReturnDocument.AFTER
            )
        except DuplicateKeyError:
            # Two first votes raced; the second one replaces the first.
            row = await collection.find_one_and_update(
                key, update, upsert=True, return_document=ReturnDocument.AFTER
            )
        return ItemFeedback(
            id=str(row["_id"]),
            user_id=row["user_id"],
            item_id=row["item_id"],
            value=row["value"],
            updated_at=aware_utc(row["updated_at"]),
        )

    async def values_for(self, user_id: str, item_ids: Sequence[str]) -> dict[str, int]:
        if not item_ids:
            return {}
        docs = await ItemFeedbackDocument.find(
            {"user_id": user_id, "item_id": {"$in": list(item_ids)}}
        ).to_list()
        return {d.item_id: d.value for d in docs}

    async def delete(self, user_id: str, item_id: str) -> None:
        await ItemFeedbackDocument.get_pymongo_collection().delete_one(
            {"user_id": user_id, "item_id": item_id}
        )


class InMemoryFeedbackRepository:
    def __init__(self) -> None:
        self._rows: dict[tuple[str, str], ItemFeedback] = {}

    async def set(
        self, user_id: str, item_id: str, value: int, updated_at: datetime
    ) -> ItemFeedback:
        key = (user_id, item_id)
        old = self._rows.get(key)
        row = ItemFeedback(old.id if old else str(uuid4()), user_id, item_id, value, updated_at)
        self._rows[key] = row
        return row

    async def values_for(self, user_id: str, item_ids: Sequence[str]) -> dict[str, int]:
        return {
            i: self._rows[(user_id, i)].value for i in item_ids if (user_id, i) in self._rows
        }

    async def delete(self, user_id: str, item_id: str) -> None:
        self._rows.pop((user_id, item_id), None)
