"""Per-user chat threads. History is conversation only; grounding is rebuilt each turn."""

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum

from app.domain.entities import utc_now


class ChatThreadMode(str, Enum):
    LIBRARY = "library"
    POST = "post"
    PAPER = "paper"
    CONCEPT = "concept"


ITEM_THREAD_MODES = frozenset({ChatThreadMode.POST, ChatThreadMode.PAPER})
TITLE_MAX_CHARS = 80


def thread_title(question: str) -> str:
    """First user question, collapsed and trimmed for the history list."""
    text = " ".join(question.split())
    if len(text) <= TITLE_MAX_CHARS:
        return text
    return text[: TITLE_MAX_CHARS - 1].rstrip() + "…"


def clean_title(title: str) -> str:
    """A user-chosen title, collapsed and trimmed the same way."""
    return thread_title(title)


@dataclass
class ChatThread:
    id: str
    user_id: str
    mode: ChatThreadMode
    item_id: str = ""
    item_title: str = ""
    concept: str = ""
    title: str = ""
    pinned: bool = False
    last_seq: int = 0
    summary: str = ""
    summary_through_seq: int = 0
    created_at: datetime = field(default_factory=utc_now)
    updated_at: datetime = field(default_factory=utc_now)
    message_count: int = 0


@dataclass
class ChatSourceRecord:
    n: int
    item_id: str
    title: str
    url: str
    source_name: str


@dataclass
class ChatTurnRecord:
    """One completed question and answer. Stored as a single document."""

    id: str
    thread_id: str
    user_id: str
    seq: int
    client_id: str
    question: str
    answer: str
    sources: list[ChatSourceRecord] = field(default_factory=list)
    follow_ups: list[str] = field(default_factory=list)
    scope: str = "in"
    model: str = ""
    input_tokens: int = 0
    output_tokens: int = 0
    created_at: datetime = field(default_factory=utc_now)
