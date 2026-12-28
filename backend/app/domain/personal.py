"""Private per-user state attached to raw items."""

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class Bookmark:
    id: str
    user_id: str
    item_id: str
    created_at: datetime


@dataclass(frozen=True)
class ItemFeedback:
    id: str
    user_id: str
    item_id: str
    value: int  # 1 (up) or -1 (down); no vote means no record
    updated_at: datetime
