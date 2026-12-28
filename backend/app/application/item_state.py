"""Attach one reader's private state to cards that were already built."""

import asyncio
from collections.abc import Sequence

from app.domain.entities import FeedItem
from app.domain.ports import BookmarkRepository, FeedbackRepository


class ItemState:
    def __init__(self, bookmarks: BookmarkRepository, feedback: FeedbackRepository) -> None:
        self._bookmarks = bookmarks
        self._feedback = feedback

    async def enrich(self, user_id: str, items: Sequence[FeedItem]) -> list[FeedItem]:
        """Set the reader's flags in place. Keeps the given order."""
        items = list(items)
        if not items:
            return items
        ids = [i.raw.id for i in items]
        saved, votes = await asyncio.gather(
            self._bookmarks.saved_ids(user_id, ids),
            self._feedback.values_for(user_id, ids),
        )
        for item in items:
            item.bookmarked = item.raw.id in saved
            item.feedback = votes.get(item.raw.id, 0)
        return items
