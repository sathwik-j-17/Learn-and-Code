"""Summary prompt access. The wording lives in app/prompts/summary/vN.md (see app/prompts)."""

from app.domain.card import FACT_LABELS, TYPE_LABELS
from app.domain.entities import CollectedItem, RawItemRecord
from app.domain.enums import ItemKind
from app.prompts import RenderedPrompt, get_prompt

# Cache key for generated summaries: bump by adding a new app/prompts/summary/vN.md.
PROMPT_VERSION = get_prompt("summary").version

# Keep prompts small: lazy summaries are cheap only if the input is bounded, and free
# hosted tiers (Groq: ~8k tokens/minute) allow only a few opens per minute otherwise.
MAX_EXTRACT_CHARS = 6_000


def _truncate(text: str) -> str:
    extract = text.strip()
    if len(extract) > MAX_EXTRACT_CHARS:
        extract = extract[:MAX_EXTRACT_CHARS] + "\n[truncated]"
    return extract


def build_summary_prompt(
    title: str,
    url: str,
    source_name: str,
    extracted_content: str,
    kind: ItemKind = ItemKind.NEWS,
    known: dict[str, str] | None = None,
) -> RenderedPrompt:
    """summary/v4: the type template (kind) picks the fact labels; `known` are the facts the
    item's own metadata already proves, shown to the model so it does not guess them."""
    known_text = "; ".join(f"{k}: {v}" for k, v in (known or {}).items()) or "none"
    return get_prompt("summary").render(
        kind_label=TYPE_LABELS[kind],
        source_name=source_name,
        title=title,
        url=url,
        fact_labels=", ".join(FACT_LABELS[kind]),
        known_facts=known_text,
        extract=_truncate(extracted_content),
    )


def build_deep_dive_prompt(
    title: str, source_name: str, article: str, kind: ItemKind = ItemKind.NEWS
) -> RenderedPrompt:
    return get_prompt("deep_dive").render(
        kind_label=TYPE_LABELS[kind],
        title=title,
        source_name=source_name,
        article=_truncate(article),
    )


def item_text(item: CollectedItem | RawItemRecord) -> str:
    """Best grounded text for an item: fetched body if longer, else the extract."""
    best = getattr(item, "best_text", None)
    return best if isinstance(best, str) and best else item.extracted_content
