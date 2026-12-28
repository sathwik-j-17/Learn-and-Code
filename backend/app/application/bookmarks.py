"""Private read-later list. Never calls an LLM and never changes ranking."""

from collections.abc import Sequence

from app.application.dto import ItemNotFoundError
from app.application.list_feed import to_feed_item
from app.domain.entities import FeedItem, utc_now
from app.domain.personal import Bookmark
from app.domain.ports import BookmarkRepository, Ranker, RawItemRepository

# The Saved view stays finite, like the feed.
SAVED_LIMIT = 100


class Bookmarks:
    def __init__(
        self, store: BookmarkRepository, raw_items: RawItemRepository, ranker: Ranker
    ) -> None:
        self._store = store
        self._raw_items = raw_items
        self._ranker = ranker

    async def save(self, user_id: str, item_id: str) -> tuple[Bookmark, FeedItem]:
        raw = await self._raw_items.get(item_id)
        if raw is None:
            raise ItemNotFoundError(item_id)
        bookmark = await self._store.add(user_id, raw.id, utc_now())
        item = to_feed_item(raw, self._ranker.score(raw))
        item.bookmarked = True
        return bookmark, item

    async def list_saved(self, user_id: str, limit: int = SAVED_LIMIT) -> Sequence[FeedItem]:
        """Newest bookmark first. Items gone from the library are left out."""
        rows = await self._store.list_for_user(user_id, min(limit, SAVED_LIMIT))
        found = {r.id: r for r in await self._raw_items.get_many([b.item_id for b in rows])}
        items: list[FeedItem] = []
        for row in rows:
            raw = found.get(row.item_id)
            if raw is None:
                continue
            item = to_feed_item(raw, self._ranker.score(raw))
            item.bookmarked = True
            items.append(item)
        return items

    async def delete(self, user_id: str, item_id: str) -> None:
        raw = await self._raw_items.get(item_id)
        await self._store.delete(user_id, raw.id if raw is not None else item_id)
