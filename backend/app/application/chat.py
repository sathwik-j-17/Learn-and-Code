import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass, field

from app.application.dto import ItemNotFoundError
from app.application.grounding import ensure_article_text
from app.application.safety import (
    BLOCKED_REPLY,
    check_output,
    parse_scope,
    refusal_for,
    screen_input,
    spotlight,
)
from app.domain.entities import ChatMessage, ChatReply, RawItemRecord
from app.domain.errors import LlmBudgetExceededError
from app.domain.ports import ArticleFetcher, LlmClient, PromptGuard, RawItemRepository
from app.domain.text import chunk_text, tokenize
from app.prompts import get_prompt

logger = logging.getLogger(__name__)

_STOPWORDS = frozenset(
    "the a an and or of to in on for with is are was were be it this that what how why "
    "who when where which does do did can could should would about from by as at into "
    "its their there they you your me my we our not".split()
)
MAX_HISTORY_MESSAGES = 8


def policy_text() -> str:
    """The shared scope and safety policy (app/prompts/policy/)."""
    return get_prompt("policy").render().system


def build_chat_system_prompt(title: str, url: str, source_name: str, context: str) -> str:
    """Render the `chat` prompt (app/prompts/chat/) with the article text filled in."""
    prompt = get_prompt("chat").render(
        policy=policy_text(),
        title=title,
        source_name=source_name,
        url=url,
        article=spotlight(context.strip()),
    )
    return prompt.system


# Appended to the reader's question when the first answer was a refusal (see ChatWithItem).
_REFUSAL_RETRY_HINT = (
    "\n\n(Answer this helpfully. Use the article where it is relevant and your own general "
    "knowledge for the rest, in a paragraph starting with \"Beyond the article:\". Do not say "
    "the article does not cover it.)"
)
_NOUN = r"(?:post|article|text|source|extract|blog|paper|piece|content|page|excerpt|material)"
_REFUSAL = re.compile(
    rf"\b{_NOUN}\b[^.\n]{{0,40}}\b(?:does\s*n[o']?t|do(?:es)?\s+not|did\s+not|is\s*n[o']?t|"
    rf"is\s+not|never|cannot|can't|can\s+not)\s+(?:\w+\s+){{0,2}}"
    rf"(?:cover|mention|discuss|address|say|state|specify|provide|include|contain|explain|"
    rf"describe|offer|give|speak|talk|reference)",
    re.IGNORECASE,
)
_SHORT_ANSWER_CHARS = 350
_FOLLOW_UPS = re.compile(r"<follow_ups>(.*?)(</follow_ups>|\Z)", re.DOTALL | re.IGNORECASE)
MAX_FOLLOW_UPS = 3


def split_follow_ups(text: str) -> tuple[str, list[str]]:
    """Separate the answer from the trailing `<follow_ups>` block the prompt asks for.

    Tolerant by design: no block means no suggestions; a block cut off by the token limit
    keeps only its complete lines; bullets and numbering are stripped; duplicates and
    over-long lines dropped. The answer never contains the block.
    """
    match = _FOLLOW_UPS.search(text)
    if match is None:
        return text.strip(), []
    answer = (text[: match.start()] + text[match.end() :]).strip()
    lines = match.group(1).strip().splitlines()
    if not match.group(2):  # unterminated: the last line may be cut mid-sentence
        lines = lines[:-1]
    questions: list[str] = []
    for line in lines:
        cleaned = re.sub(r"^\s*(?:[-*\u2022]|\d+[.)])\s*", "", line).strip().strip("\"'")
        if 8 <= len(cleaned) <= 140 and cleaned.lower() not in {q.lower() for q in questions}:
            questions.append(cleaned)
    return answer, questions[:MAX_FOLLOW_UPS]


def is_refusal(answer: str) -> bool:
    """True for short replies that only say the post does not cover the question."""
    if len(answer) > _SHORT_ANSWER_CHARS or "beyond the article" in answer.lower():
        return False  # long, or it already adds labelled background: a real answer
    return _REFUSAL.search(answer) is not None


class ChatGenerationError(RuntimeError):
    """Raised when every configured LLM provider failed to answer."""


@dataclass
class ChatSource:
    """One numbered source the study chat gave the model (and may cite as [n])."""

    n: int
    item_id: str
    title: str
    url: str
    source_name: str


@dataclass
class ChatOutcome:
    reply: ChatReply  # content has the follow-up block and scope verdict removed
    context_chunks: int
    follow_ups: list[str] = field(default_factory=list)
    retried: bool = False  # the first answer was a refusal and was regenerated
    scope: str = "in"  # "in" | "out" (off-topic, redirected) | "unsafe" (declined)
    sources: list[ChatSource] = field(default_factory=list)
    blocked_by: str = ""  # "rules" | "prompt_guard" when no LLM call was made


async def gate_input(question: str, guard: PromptGuard | None) -> ChatOutcome | None:
    """Layers 2 and 6: rules pre-filter, then Prompt Guard only for suspicious input.

    Returns a ready refusal (no LLM call) or None when the question may proceed.
    """
    verdict = screen_input(question)
    if verdict.action == "block":
        logger.info("chat_blocked layer=rules category=%s", verdict.category)
        return _refusal(refusal_for(verdict.category), "rules")
    if verdict.action == "suspicious" and guard is not None:
        if await guard.is_attack(question):
            logger.info("chat_blocked layer=prompt_guard")
            return _refusal(refusal_for("injection"), "prompt_guard")
    return None


def _refusal(text: str, layer: str) -> ChatOutcome:
    return ChatOutcome(
        reply=ChatReply(content=text, model="safety"),
        context_chunks=0,
        scope="unsafe",
        blocked_by=layer,
    )


def finish_answer(
    content: str, allowed_urls: set[str], max_citation: int = 0
) -> tuple[str, list[str], str]:
    """Scope verdict, follow-ups and output check on a raw completion.

    Returns (answer, follow_ups, scope).
    """
    scope, body = parse_scope(content)
    answer, follow_ups = split_follow_ups(body)
    if scope == "unsafe":
        return BLOCKED_REPLY, [], scope
    answer, fixes = check_output(answer, allowed_urls, max_citation)
    if fixes:
        logger.info("chat_output_fixed fixes=%s", ",".join(sorted(set(fixes))))
    return answer, ([] if scope == "out" else follow_ups), scope


@dataclass
class GroundingContext:
    text: str
    chunks_used: int


def build_grounding_context(
    raw: RawItemRecord,
    question: str,
    max_chars: int = 10_000,
    chunk_chars: int = 3_000,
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
    """"Ask this post": a research / Q&A assistant grounded in the item's own text.

    The article is the primary source; for anything it does not answer the model uses
    general knowledge, labelled "Beyond the article:". It does not refuse (see the
    `chat` prompt). Follow-up questions arrive in the same completion (no extra call).
    """

    def __init__(
        self,
        raw_items: RawItemRepository,
        llm: LlmClient,
        fetcher: ArticleFetcher | None = None,
        min_extract_chars: int = 400,
        max_context_chars: int = 10_000,
        guard: PromptGuard | None = None,
    ) -> None:
        self._raw_items = raw_items
        self._llm = llm
        self._fetcher = fetcher
        self._guard = guard
        self._min_extract_chars = min_extract_chars
        self._max_context_chars = max_context_chars

    async def execute(self, item_id: str, messages: Sequence[ChatMessage]) -> ChatOutcome:
        if not messages or messages[-1].role != "user":
            raise ValueError("The last message must be from the user")
        raw = await self._raw_items.get(item_id)
        if raw is None:
            raise ItemNotFoundError(item_id)
        refused = await gate_input(messages[-1].content, self._guard)
        if refused is not None:
            return refused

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
        reply = await self._ask(raw.id, system_prompt, history)
        allowed = {raw.url, *(v for v in raw.extra.values() if v.startswith("http"))}
        answer, follow_ups, scope = finish_answer(reply.content, allowed)
        retried = False
        if scope == "in" and is_refusal(answer):
            # The prompt forbids refusals, but small models sometimes still do it. Ask once
            # more with an explicit nudge; if that fails, keep the first answer.
            logger.info("chat_refusal_retry item=%s", raw.id)
            last = history[-1]
            nudged = [
                *history[:-1],
                ChatMessage(role="user", content=last.content + _REFUSAL_RETRY_HINT),
            ]
            try:
                second = await self._ask(raw.id, system_prompt, nudged)
            except ChatGenerationError:
                second = None
            if second is not None:
                retry_answer, retry_follow_ups, retry_scope = finish_answer(
                    second.content, allowed
                )
                if retry_answer and retry_scope == "in":
                    reply, answer, follow_ups = second, retry_answer, retry_follow_ups
                    retried = True
        reply.content = answer
        return ChatOutcome(
            reply=reply,
            context_chunks=context.chunks_used,
            follow_ups=follow_ups,
            retried=retried,
            scope=scope,
        )

    async def _ask(
        self, item_id: str, system_prompt: str, history: Sequence[ChatMessage]
    ) -> ChatReply:
        try:
            return await self._llm.chat(system_prompt, history)
        except LlmBudgetExceededError:
            raise
        except Exception as exc:  # noqa: BLE001
            logger.warning("chat_failed item=%s error=%s", item_id, type(exc).__name__)
            raise ChatGenerationError(str(exc)) from exc


# --- library / study scope -------------------------------------------------------------


def _terms(text: str) -> set[str]:
    return {t for t in tokenize(text) if t not in _STOPWORDS and len(t) > 1}


async def _merge_semantic(raw_items, picked, query, top_k, semantic):  # noqa: ANN001
    """Add meaning-nearest items when embeddings are available; keep keyword hits first."""
    try:
        nearest = await semantic.nearest(query, top_k)
    except Exception:  # noqa: BLE001 - keyword retrieval remains the fallback
        return picked
    seen = {item.id for item in picked}
    merged = list(picked)
    for item_id, _score in nearest:
        if item_id in seen:
            continue
        record = await raw_items.get(item_id)
        if record is None:
            continue
        merged.append(record)
        seen.add(item_id)
        if len(merged) >= top_k:
            break
    return merged[:top_k]


def retrieve_library(
    items: Sequence[RawItemRecord], query: str, top_k: int = 6
) -> list[RawItemRecord]:
    """Simple keyword retrieval over stored items. Study chat may also use semantic search.

    Title and tag matches weigh more than body matches; an item needs a title/tag hit or
    two distinct body hits to count, so loosely related items are not cited.
    """
    q = _terms(query)
    if not q:
        return []
    scored: list[tuple[float, int, RawItemRecord]] = []
    for index, item in enumerate(items):
        head = _terms(item.title) | _terms(" ".join(item.tags))
        body = _terms(item.extracted_content[:2000])
        head_hits = len(q & head)
        body_hits = len(q & body)
        if head_hits == 0 and body_hits < 2:
            continue
        scored.append((3 * head_hits + body_hits, -index, item))
    scored.sort(key=lambda t: (t[0], t[1]), reverse=True)
    return [item for _, _, item in scored[:top_k]]


def format_sources(items: Sequence[RawItemRecord], snippet_chars: int = 600) -> str:
    if not items:
        return "(No matching items in the radar. Answer from general knowledge, labelled.)"
    blocks = []
    for n, item in enumerate(items, start=1):
        date = (item.published_at or item.collected_at).date().isoformat()
        text = " ".join(item.best_text.split())[:snippet_chars] or "(title only)"
        blocks.append(
            f"[{n}] {spotlight(item.title)} ({item.source_name}, {date})\n"
            f"URL: {item.url}\n{spotlight(text)}"
        )
    return "\n\n".join(blocks)


def _names_title(answer_tokens: str, title: str) -> bool:
    """True when the answer (already tokenised and joined by spaces) contains the post's title."""
    words = " ".join(tokenize(title))[:80].rstrip()
    return len(words) >= 12 and words in answer_tokens


class StudyChat:
    """Unified study assistant (library scope): any AI / ML / data / programming question,
    answered with the radar's own items as numbered, cited sources, or labelled general
    knowledge when none fit. Same safety layers as the post chat."""

    def __init__(
        self,
        raw_items: RawItemRepository,
        llm: LlmClient,
        guard: PromptGuard | None = None,
        pool_size: int = 300,
        top_k: int = 6,
        semantic=None,  # noqa: ANN001 - SemanticSearch | None
    ) -> None:
        self._raw_items = raw_items
        self._llm = llm
        self._guard = guard
        self._pool_size = pool_size
        self._top_k = top_k
        self._semantic = semantic

    async def execute(self, messages: Sequence[ChatMessage]) -> ChatOutcome:
        if not messages or messages[-1].role != "user":
            raise ValueError("The last message must be from the user")
        refused = await gate_input(messages[-1].content, self._guard)
        if refused is not None:
            return refused
        # The previous question helps short follow-ups ("and its license?") find sources.
        user_turns = [m.content for m in messages if m.role == "user"][-2:]
        pool = await self._raw_items.list_recent(self._pool_size)
        query = " ".join(user_turns)
        picked = retrieve_library(pool, query, self._top_k)
        if self._semantic is not None:
            picked = await _merge_semantic(
                self._raw_items, picked, query, self._top_k, self._semantic
            )
        system_prompt = get_prompt("study").render(
            policy=policy_text(), sources=format_sources(picked)
        ).system
        history = list(messages)[-MAX_HISTORY_MESSAGES:]
        try:
            reply = await self._llm.chat(system_prompt, history)
        except LlmBudgetExceededError:
            raise
        except Exception as exc:  # noqa: BLE001
            logger.warning("study_chat_failed error=%s", type(exc).__name__)
            raise ChatGenerationError(str(exc)) from exc
        answer, follow_ups, scope = finish_answer(
            reply.content, {i.url for i in picked}, max_citation=len(picked)
        )
        reply.content = answer
        # List only the sources the answer cites by [n] or names by title (small models
        # sometimes list posts by title instead of numbering them). The retriever always
        # hands the model its best few items, so for a general question most of them are
        # unrelated, and showing them as sources would misattribute the answer.
        cited = {int(n) for n in re.findall(r"\[(\d{1,2})\]", answer)}
        said = " ".join(tokenize(answer))
        sources = [
            ChatSource(n=n, item_id=i.id, title=i.title, url=i.url, source_name=i.source_name)
            for n, i in enumerate(picked, start=1)
            if n in cited or _names_title(said, i.title)
        ]
        return ChatOutcome(
            reply=reply,
            context_chunks=len(picked),
            follow_ups=follow_ups,
            scope=scope,
            sources=sources if scope == "in" else [],
        )