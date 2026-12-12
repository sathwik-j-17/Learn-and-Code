"""Summary prompt access. The wording lives in app/prompts/summary/vN.md (see app/prompts)."""

from app.prompts import RenderedPrompt, get_prompt

# Cache key for generated summaries: bump by adding a new app/prompts/summary/vN.md.
PROMPT_VERSION = get_prompt("summary").version

# Keep prompts small: lazy summaries are cheap only if the input is bounded, and free
# hosted tiers (Groq: ~8k tokens/minute) allow only a few opens per minute otherwise.
MAX_EXTRACT_CHARS = 6_000


def build_summary_prompt(
    title: str, url: str, source_name: str, extracted_content: str
) -> RenderedPrompt:
    extract = extracted_content.strip()
    if len(extract) > MAX_EXTRACT_CHARS:
        extract = extract[:MAX_EXTRACT_CHARS] + "\n[truncated]"
    return get_prompt("summary").render(
        source_name=source_name, title=title, url=url, extract=extract
    )


def item_text(item) -> str:  # noqa: ANN001 - CollectedItem | RawItemRecord
    """Best grounded text for an item: fetched body if longer, else the extract."""
    best = getattr(item, "best_text", None)
    return best if isinstance(best, str) and best else item.extracted_content
