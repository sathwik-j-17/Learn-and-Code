import logging
from collections.abc import Sequence
from dataclasses import dataclass

from app.application.dto import ItemNotFoundError
from app.application.grounding import ensure_article_text
from app.domain.entities import ChatMessage, ChatReply, RawItemRecord
from app.domain.ports import ArticleFetcher, LlmClient, RawItemRepository
from app.domain.text import chunk_text, tokenize

logger = logging.getLogger(__name__)

_STOPWORDS = frozenset(
    "the a an and or of to in on for with is are was were be it this that what how why "
    "who when where which does do did can could should would about from by as at into "
    "its their there they you your me my we our not".split()
)
MAX_HISTORY_MESSAGES = 8

CHAT_SYSTEM_PROMPT = """You are the "chat with this post" assistant for AI Knowledge Radar.
Answer the reader's questions using ONLY the source text below.
If the answer is not in the source text, say that the post does not cover it.
Do not invent numbers, dates, benchmarks or claims. Keep answers short and plain.

Title: {title}
Source: {source_name}
URL: {url}

Source text:
{context}
"""


def build_chat_system_prompt(title: str, url: str, source_name: str, context: str) -> str:
    return CHAT_SYSTEM_PROMPT.format(
        title=title, source_name=source_name, url=url, context=context.strip()
    )


class ChatGenerationError(RuntimeError):
    """Raised when every configured LLM provider failed to answer."""


@dataclass
class ChatOutcome:
    reply: ChatReply
    context_chunks: int


@dataclass
class GroundingContext:
    text: str
    chunks_used: int


def build_grounding_context(
    raw: RawItemRecord,
    question: str,
    max_chars: int = 12_000,
    chunk_chars: int = 3_200,
    overlap_chars: int = 400,
    top_k: int = 3,
) -> GroundingContext:
    """Extract-in-context first; for long articles pick the chunks closest to the question.

    Chunks (~800 tokens with overlap) are scored by lexical overlap with the question
    and kept in document order. No embeddings or vector DB needed for one post.
    """
    extract = raw.extracted_content.strip()
    body = raw.full_text.strip()
    text = body if len(body) > len(extract) else extract
    header = f"Summary from the source: {extract}\n\n" if body and extract and text is body else ""

    if not text:
        return GroundingContext(
            text="(Only the title is available for this item; no article text could be loaded.)",
            chunks_used=0,
        )
    if len(header) + len(text) <= max_chars:
        return GroundingContext(text=header + text, chunks_used=1)

    chunks = chunk_text(text, chunk_chars=chunk_chars, overlap_chars=overlap_chars)
    q_terms = {t for t in tokenize(question) if t not in _STOPWORDS and len(t) > 2}

    def score(chunk: str) -> int:
        tokens = tokenize(chunk)
        return sum(1 for t in tokens if t in q_terms)

    ranked = sorted(range(len(chunks)), key=lambda i: (score(chunks[i]), -i), reverse=True)
    picked = sorted(ranked[:top_k]) if q_terms else list(range(min(top_k, len(chunks))))
    selected = "\n\n[...]\n\n".join(chunks[i] for i in picked)
    return GroundingContext(
        text=(header + selected)[: max_chars + len(header)], chunks_used=len(picked)
    )


class ChatWithItem:
    """"Chat with this post": answers grounded only in the item's own text."""

    def __init__(
        self,
        raw_items: RawItemRepository,
        llm: LlmClient,
        fetcher: ArticleFetcher | None = None,
        min_extract_chars: int = 400,
        max_context_chars: int = 12_000,
    ) -> None:
        self._raw_items = raw_items
        self._llm = llm
        self._fetcher = fetcher
        self._min_extract_chars = min_extract_chars
        self._max_context_chars = max_context_chars

    async def execute(self, item_id: str, messages: Sequence[ChatMessage]) -> ChatOutcome:
        if not messages or messages[-1].role != "user":
            raise ValueError("The last message must be from the user")
        raw = await self._raw_items.get(item_id)
        if raw is None:
            raise ItemNotFoundError(item_id)

        raw = await ensure_article_text(
            raw, self._raw_items, self._fetcher, self._min_extract_chars
        )
        context = build_grounding_context(
            raw, messages[-1].content, max_chars=self._max_context_chars
        )
        system_prompt = build_chat_system_prompt(
            raw.title, raw.url, raw.source_name, context.text
        )
        history = list(messages)[-MAX_HISTORY_MESSAGES:]
        try:
            reply = await self._llm.chat(system_prompt, history)
        except Exception as exc:  # noqa: BLE001
            logger.warning("chat_failed item=%s error=%s", raw.id, type(exc).__name__)
            raise ChatGenerationError(str(exc)) from exc
        return ChatOutcome(reply=reply, context_chunks=context.chunks_used)
