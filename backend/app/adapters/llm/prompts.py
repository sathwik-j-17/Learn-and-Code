PROMPT_VERSION = "v1"

SYSTEM_PROMPT = """You are an analyst for AI Knowledge Radar.
Explain a Generative AI development using ONLY the provided source extract.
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
    return (
        f"Source: {source_name}\n"
        f"Title: {title}\n"
        f"URL: {url}\n\n"
        f"Extract:\n{extracted_content.strip()}\n"
    )
