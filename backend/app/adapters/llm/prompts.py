PROMPT_VERSION = "v2"

# Keep prompts small: lazy summaries are cheap only if the input is bounded, and free
# hosted tiers (Groq: ~8k tokens/minute) allow only a few opens per minute otherwise.
MAX_EXTRACT_CHARS = 6_000

SYSTEM_PROMPT = """You are an analyst for AI Knowledge Radar.
Explain a Generative AI development in plain language for a busy engineer,
using ONLY the provided source extract.
Do not invent benchmarks, dates, product claims, or technical details.
If information is missing, say so in uncertainty_notes.
Return strict JSON with keys:
title, summary_30s, problem, how_it_works, why_it_matters, who_should_care,
category, deep_dive, uncertainty_notes, relevance_score.
category must be one of: Agents, RAG, Models, Research, Developer Tools,
Infrastructure, Product, Other.
relevance_score is a float from 0 to 1 for relevance to Generative AI /
AI engineering.
"""


def build_user_prompt(title: str, url: str, source_name: str, extracted_content: str) -> str:
    extract = extracted_content.strip()
    if len(extract) > MAX_EXTRACT_CHARS:
        extract = extract[:MAX_EXTRACT_CHARS] + "\n[truncated]"
    return f"Source: {source_name}\nTitle: {title}\nURL: {url}\n\nExtract:\n{extract}\n"


def item_text(item) -> str:  # noqa: ANN001 - CollectedItem | RawItemRecord
    """Best grounded text for an item: fetched body if longer, else the extract."""
    best = getattr(item, "best_text", None)
    return best if isinstance(best, str) and best else item.extracted_content
