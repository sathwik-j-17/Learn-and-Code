"""Ask this concept: a short cited definition plus related radar items, kept as a thread."""

from __future__ import annotations

import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING

from app.application.chat import (
    MAX_HISTORY_MESSAGES,
    ChatGenerationError,
    ChatOutcome,
    ChatSource,
    _names_title,
    finish_answer,
    format_sources,
    gate_input,
    policy_text,
)
from app.application.chat_context import library_retrieval_query
from app.application.safety import spotlight
from app.application.search import LocalSearch, SearchFilters
from app.domain.chat import ChatThread
from app.domain.entities import ChatMessage, RawItemRecord
from app.domain.errors import LlmBudgetExceededError
from app.domain.ports import LlmClient, PromptGuard
from app.domain.relevance import Hit
from app.domain.text import tokenize
from app.prompts import get_prompt

if TYPE_CHECKING:
    from app.application.chat_threads import ChatThreads

logger = logging.getLogger(__name__)

CONCEPT_MIN = 2
CONCEPT_MAX = 80
RELATED_LIMIT = 8
THIN_NOTE = "The radar has little stored on this."
GENERAL = "General knowledge:"

_DEFINE = (
    "Define the concept. Write one short definition paragraph with the concept's standard, "
    "widely accepted meaning, then one short paragraph on why a builder might care. The "
    "related items may only mention the concept in passing or criticize it, so use them as "
    "supporting examples and do not turn one item's claim into the definition. Cite related "
    "items where they support a claim."
)
_FOLLOW_UP = (
    "Answer the learner's latest question in the context of this concept. Lead with the "
    "direct answer. Do not repeat the earlier definition unless asked."
)
_THIN = (
    f'The radar has little stored on this concept. Say so with the sentence "{THIN_NOTE}" '
    "and do not present general knowledge as radar coverage."
)
_COVERED = "The radar has items that match this concept. Use them where they help."


class InvalidConceptError(ValueError):
    """The concept is empty, too short or too long."""


def clean_concept(text: str) -> str:
    concept = " ".join(text.split())
    if not CONCEPT_MIN <= len(concept) <= CONCEPT_MAX:
        raise InvalidConceptError(concept)
    return concept


def is_thin(hits: Sequence[Hit]) -> bool:
    """Weak retrieval: no hits, or none that matched the concept's own words."""
    return not any(hit.via != "meaning" and hit.matched for hit in hits)


def concept_retrieval_query(concept: str, question: str, previous: str | None) -> str:
    prior = previous if previous and previous.strip().lower() != concept.lower() else None
    return f"{concept} {library_retrieval_query(question, prior)}"


def _label_general(answer: str) -> str:
    """Label the first paragraph of an uncited answer as general knowledge."""
    paragraphs = [p.strip() for p in re.split(r"\n{2,}", answer.strip()) if p.strip()]
    for index, paragraph in enumerate(paragraphs):
        prefix = ""
        if paragraph.lower().startswith(THIN_NOTE.lower()):
            prefix = THIN_NOTE
            paragraph = paragraph[len(THIN_NOTE) :].strip()
            if not paragraph:
                continue
        if not paragraph.lower().startswith(GENERAL.lower()):
            paragraph = f"{GENERAL} {paragraph}"
        paragraphs[index] = f"{prefix}\n\n{paragraph}" if prefix else paragraph
        break
    return "\n\n".join(paragraphs)


def _mark_thin(answer: str) -> str:
    """Lead a thin-library definition with the thin-library sentence."""
    paragraphs = []
    for paragraph in re.split(r"\n{2,}", answer.strip()):
        paragraph = paragraph.strip()
        if paragraph.lower().startswith(THIN_NOTE.lower()):
            paragraph = paragraph[len(THIN_NOTE) :].strip()
        elif paragraph.lower().startswith(f"{GENERAL} {THIN_NOTE}".lower()):
            rest = paragraph[len(GENERAL) + 1 + len(THIN_NOTE) :].strip()
            paragraph = f"{GENERAL} {rest}" if rest else ""
        if paragraph:
            paragraphs.append(paragraph)
    if any("little stored" in p.lower() for p in paragraphs):
        return "\n\n".join(paragraphs)
    return "\n\n".join([THIN_NOTE, *paragraphs])


class ConceptChat:
    """Generates concept answers grounded in LocalSearch hits."""

    def __init__(
        self, search: LocalSearch, llm: LlmClient, guard: PromptGuard | None = None
    ) -> None:
        self._search = search
        self._llm = llm
        self._guard = guard

    async def define(self, concept: str) -> tuple[ChatOutcome, list[Hit]]:
        refused = await gate_input(concept, self._guard)
        if refused is not None:
            return refused, []
        hits = await self._hits(concept)
        messages = [ChatMessage(role="user", content=f"What is {concept}?")]
        outcome = await self._answer(concept, hits, messages, _DEFINE, thin=is_thin(hits))
        if outcome.scope == "in" and is_thin(hits):
            outcome.reply.content = _mark_thin(outcome.reply.content)
        return outcome, hits

    async def follow_up(
        self,
        concept: str,
        messages: Sequence[ChatMessage],
        previous: str | None = None,
    ) -> ChatOutcome:
        if not messages or messages[-1].role != "user":
            raise ValueError("The last message must be from the user")
        question = messages[-1].content
        refused = await gate_input(question, self._guard)
        if refused is None:
            # A refused concept stays refused for later turns on its thread.
            refused = await gate_input(concept, self._guard)
        if refused is not None:
            return refused
        query = concept_retrieval_query(concept, question, previous)
        hits = await self._hits(query)
        about = await self._hits(concept)
        merged = _merge(hits, about)
        return await self._answer(concept, merged, messages, _FOLLOW_UP, thin=is_thin(about))

    async def _hits(self, query: str) -> list[Hit]:
        # Same pool as the feed and library chat: web-search leftovers stay out.
        found = await self._search.execute(query, RELATED_LIMIT, SearchFilters(collected_only=True))
        return found.hits

    async def _answer(
        self,
        concept: str,
        hits: Sequence[Hit],
        messages: Sequence[ChatMessage],
        task: str,
        *,
        thin: bool,
    ) -> ChatOutcome:
        picked = [hit.record for hit in hits]
        system_prompt = (
            get_prompt("concept")
            .render(
                policy=policy_text(),
                concept=spotlight(concept).replace("<", "(").replace(">", ")"),
                task=task,
                coverage=_THIN if thin else _COVERED,
                sources=format_sources(picked, snippet_chars=400),
            )
            .system
        )
        history = list(messages)[-MAX_HISTORY_MESSAGES:]
        try:
            reply = await self._llm.chat(system_prompt, history)
        except LlmBudgetExceededError:
            raise
        except Exception as exc:  # noqa: BLE001
            logger.warning("concept_chat_failed error=%s", type(exc).__name__)
            raise ChatGenerationError(str(exc)) from exc
        answer, follow_ups, scope = finish_answer(
            reply.content, {i.url for i in picked}, max_citation=len(picked)
        )
        if not answer:
            raise ChatGenerationError("Empty concept answer")
        reply.content = answer
        cited = {int(n) for n in re.findall(r"\[(\d{1,2})\]", answer)}
        said = " ".join(tokenize(answer))
        sources = [
            ChatSource(n=n, item_id=i.id, title=i.title, url=i.url, source_name=i.source_name)
            for n, i in enumerate(picked, start=1)
            if n in cited or _names_title(said, i.title)
        ]
        if scope == "in" and not sources:
            reply.content = _label_general(answer)
        return ChatOutcome(
            reply=reply,
            context_chunks=len(picked),
            follow_ups=follow_ups,
            scope=scope,
            sources=sources if scope == "in" else [],
        )


def _merge(first: Sequence[Hit], second: Sequence[Hit]) -> list[Hit]:
    """Alternate question hits and concept hits so the concept stays in view."""
    merged: dict[str, Hit] = {}
    for index in range(max(len(first), len(second))):
        for hits in (first, second):
            if index < len(hits) and len(merged) < RELATED_LIMIT:
                merged.setdefault(hits[index].record.id, hits[index])
    return list(merged.values())


@dataclass
class AskConceptResult:
    concept: str
    outcome: ChatOutcome
    related: list[RawItemRecord]
    thread: ChatThread


class AskConcept:
    def __init__(self, chat: ConceptChat, threads: ChatThreads) -> None:
        self._chat = chat
        self._threads = threads

    async def execute(self, user_id: str, text: str) -> AskConceptResult:
        concept = clean_concept(text)
        outcome, hits = await self._chat.define(concept)
        thread = await self._threads.start_concept_thread(user_id, concept, outcome)
        related = [hit.record for hit in hits] if outcome.scope == "in" else []
        if is_thin(hits):
            # Meaning-only neighbours are often loose; show only those the answer used.
            cited = {source.item_id for source in outcome.sources}
            related = [record for record in related if record.id in cited]
        return AskConceptResult(concept=concept, outcome=outcome, related=related, thread=thread)
