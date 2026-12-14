"""Tier 0 of the card: what a feed card shows without any LLM call.

* ``tldr``: for papers the Hugging Face ``ai_summary`` sentence that ships with the item,
  otherwise the first sentence of the source text (at most ~25 words).
* ``read_minutes``: word count of the best text we have / 200.
* ``card_tags``: up to three useful tags (noise like library names is dropped).

Also the type templates for the summary prompt and the facts the item's own metadata
already proves (stars, upvotes, authors...), which the LLM is never asked to guess.
"""

import math
import re

from app.domain.entities import RawItemRecord
from app.domain.enums import ItemKind, kind_for
from app.domain.text import normalize_ws

TLDR_MAX_WORDS = 25
_SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(])")
# Collectors write "Link to <url>" when a post has no text of its own (e.g. Hacker News).
_NO_TEXT = re.compile(r"^(link to|read more|comments?)\b", re.IGNORECASE)

_NOISE_TAGS = {
    "transformers",
    "safetensors",
    "pytorch",
    "tensorflow",
    "jax",
    "onnx",
    "gguf",
    "endpoints_compatible",
    "autotrain_compatible",
    "text-generation-inference",
    "custom_code",
    "region",
    "en",
    "stable",
}


def tldr_for(raw: RawItemRecord, kind: ItemKind | None = None) -> str:
    """A one-line description of the item from rules only. Empty when there is nothing."""
    kind = kind or kind_for(raw.source_type)
    hf_summary = normalize_ws(raw.extra.get("hf_ai_summary", ""))
    if kind == ItemKind.PAPER and hf_summary:
        return _limit_words(hf_summary, TLDR_MAX_WORDS)
    text = normalize_ws(raw.extracted_content)
    if len(text) < 25 or _NO_TEXT.match(text):
        return ""
    first = _SENTENCE.split(text, maxsplit=1)[0]
    # A teaser that only repeats the title says nothing new.
    if normalize_ws(first).lower().rstrip(".") == normalize_ws(raw.title).lower().rstrip("."):
        return ""
    return _limit_words(first, TLDR_MAX_WORDS)


def _limit_words(text: str, max_words: int) -> str:
    words = text.split()
    if len(words) <= max_words:
        return text
    return " ".join(words[:max_words]).rstrip(",;:.") + "…"


def read_minutes_for(raw: RawItemRecord) -> int:
    words = len(raw.best_text.split())
    return max(1, math.ceil(words / 200))


def card_tags_for(raw: RawItemRecord, kind: ItemKind | None = None, limit: int = 3) -> list[str]:
    kind = kind or kind_for(raw.source_type)
    tags: list[str] = []
    candidates = list(raw.tags)
    if kind == ItemKind.MODEL and raw.extra.get("pipeline_tag"):
        candidates.insert(0, raw.extra["pipeline_tag"])
    for tag in candidates:
        clean = normalize_ws(str(tag)).strip("#")
        if not clean or ":" in clean or len(clean) > 28:
            continue
        if clean.lower() in _NOISE_TAGS or clean.lower() in {t.lower() for t in tags}:
            continue
        tags.append(clean)
        if len(tags) >= limit:
            break
    return tags


# --- type templates for the summary prompt (summary/v4) ---------------------------------

TYPE_LABELS = {
    ItemKind.PAPER: "research paper",
    ItemKind.MODEL: "model on the Hugging Face Hub",
    ItemKind.REPO: "code repository",
    ItemKind.NEWS: "news or blog post",
    ItemKind.DISCUSSION: "discussion thread (Hacker News) about a linked page",
}

# Labels the model may fill in "facts", per type. It must skip a label the text does not support.
FACT_LABELS: dict[ItemKind, tuple[str, ...]] = {
    ItemKind.PAPER: ("What they tried", "Best result", "Compared with", "Caveat"),
    ItemKind.MODEL: ("Size", "Context length", "Licence", "Strengths", "How to try it"),
    ItemKind.REPO: ("What it does", "Language", "Quick start", "Similar projects"),
    ItemKind.NEWS: ("What changed", "Who is affected", "What to do next"),
    ItemKind.DISCUSSION: ("Linked content", "Top reaction", "Open questions"),
}


def _count(value: float) -> str:
    return f"{int(value):,}" if float(value).is_integer() else f"{value:,.1f}"


def known_facts(raw: RawItemRecord, kind: ItemKind | None = None) -> dict[str, str]:
    """Facts the item's own metadata proves. They override anything the model writes."""
    kind = kind or kind_for(raw.source_type)
    facts: dict[str, str] = {}
    metrics = raw.metrics
    extra = raw.extra

    def metric(key: str, label: str) -> None:
        value = metrics.get(key)
        if isinstance(value, (int, float)) and value > 0:
            facts[label] = _count(float(value))

    if kind == ItemKind.PAPER:
        if extra.get("authors"):
            facts["Authors"] = extra["authors"]
        metric("upvotes", "Upvotes")
        if extra.get("github_repo"):
            facts["Code"] = extra["github_repo"]
        if extra.get("project_page"):
            facts["Project page"] = extra["project_page"]
    elif kind == ItemKind.MODEL:
        if extra.get("pipeline_tag"):
            facts["Task"] = extra["pipeline_tag"]
        metric("likes", "Likes")
        metric("downloads", "Downloads")
    elif kind == ItemKind.REPO:
        metric("stars", "Stars")
        topics = card_tags_for(raw, kind, limit=4)
        if topics:
            facts["Topics"] = ", ".join(topics)
    elif kind == ItemKind.DISCUSSION:
        metric("points", "Points")
        metric("comments", "Comments")
        if extra.get("discussion_url"):
            facts["Discussion"] = extra["discussion_url"]
    else:
        if raw.published_at:
            facts["Published"] = raw.published_at.date().isoformat()
    return facts
