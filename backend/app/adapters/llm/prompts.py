PROMPT_VERSION = "v2"

# Keep prompts small: lazy summaries are cheap only if the input is bounded.
MAX_EXTRACT_CHARS = 12_000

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


def build_user_prompt(title: str, url: str, source_name: str, extracted_content: str) -> str:
    extract = extracted_content.strip()
    if len(extract) > MAX_EXTRACT_CHARS:
        extract = extract[:MAX_EXTRACT_CHARS] + "\n[truncated]"
    return f"Source: {source_name}\nTitle: {title}\nURL: {url}\n\nExtract:\n{extract}\n"


def build_chat_system_prompt(title: str, url: str, source_name: str, context: str) -> str:
    return CHAT_SYSTEM_PROMPT.format(
        title=title, source_name=source_name, url=url, context=context.strip()
    )


def item_text(item) -> str:  # noqa: ANN001 - CollectedItem | RawItemRecord
    """Best grounded text for an item: fetched body if longer, else the extract."""
    best = getattr(item, "best_text", None)
    return best if isinstance(best, str) and best else item.extracted_content
