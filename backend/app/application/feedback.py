"""Private thumbs up / down. Never calls an LLM."""

from app.application.dto import ItemNotFoundError
from app.domain.entities import utc_now
from app.domain.personal import ItemFeedback
from app.domain.ports import FeedbackRepository, RawItemRepository


class Feedback:
    def __init__(self, store: FeedbackRepository, raw_items: RawItemRepository) -> None:
        self._store = store
        self._raw_items = raw_items

    async def set(self, user_id: str, item_id: str, value: int) -> ItemFeedback:
        if value not in (1, -1):
            raise ValueError("feedback must be 1 or -1")
        raw = await self._raw_items.get(item_id)
        if raw is None:
            raise ItemNotFoundError(item_id)
        return await self._store.set(user_id, raw.id, value, utc_now())

    async def clear(self, user_id: str, item_id: str) -> None:
        raw = await self._raw_items.get(item_id)
        await self._store.delete(user_id, raw.id if raw is not None else item_id)
