# ADR 0002 — Raw feed, lazy summaries, live open sources

## Status

Accepted — 2026-12-09

## Context

The V1 skeleton called the LLM for every collected item during ingest. Most items are never
opened, so that spends tokens on text nobody reads, and the feed cannot show anything until
the LLM has finished. We also want free, open sources (Hugging Face, arXiv, Hacker News,
GitHub, lab RSS) instead of stubs.

## Decision

| Concern | Choice | Why |
|---|---|---|
| Ingest | Collect → dedupe → store raw items. **No LLM.** | Ingest is free; the feed is available immediately |
| Feed ranking | Freshness + source tier + engagement (points, upvotes, trendingScore, stars) + keyword AI-relevance, capped per source | Cheap, transparent, no LLM relevance score needed |
| Feed card text | Extractive snippet from the source (abstract, RSS description, repo description) | No tokens; never invents |
| Summary | Generated on first open (`POST /api/v1/items/{id}/summarize`), cached in `discoveries` | Spend only on items people read |
| Cache key | raw item id + source `content_hash` + `PROMPT_VERSION` | Regenerate only when the source or prompt changes; no time-based expiry |
| Model change | Bump `PROMPT_VERSION` to regenerate after switching models | Keeps fallback-generated summaries cached (see consequences) |
| Default LLM | Hugging Face Inference Providers router, `google/gemma-3-4b-it` | ~$0.05 / $0.10 per 1M tokens on the router (Dec 2026) |
| Fallback LLM | Groq `openai/gpt-oss-20b` | Fast, cheap ($0.17 / $0.36 per 1M), already used in the repo |
| No keys | Mock LLM | Dev and CI need no secrets |
| Chat | `POST /api/v1/items/{id}/chat`, grounded in the item text only; long bodies chunked, top chunks by lexical overlap | No vector DB needed for one post; RAG stays in V5 |
| Thin items | Fetch the article body once on first open/chat; cache it on the raw item | HF blog / DeepMind RSS are title-only |
| Spend guards | Per-client rate limits for chat (minute + day) and for summary cache misses | A shared link cannot run away with credits |
| Scheduling | APScheduler interval job in the API process; manual trigger protected by `PIPELINE_TOKEN` | ADR 0001 said "APScheduler later"; ingest is cheap so in-process is fine for one instance |

## Consequences

- The `discoveries` collection is now a summary cache; documents also store provider, token
  counts and estimated cost.
- Summaries are keyed on content and prompt version, **not** on model, because the fallback
  model would otherwise cause a regeneration on every open. To re-summarise after changing
  the default model, bump `PROMPT_VERSION`.
- Rate limits and the usage totals are in-process. With more than one API replica, move them
  to Redis and run the scheduler in one worker (V7).
- Article extraction is a dependency-free heuristic (paragraph elements). Swap in a proper
  readability library if quality becomes a problem.
- Hub trending repos (models, datasets, Spaces) live in a separate "Hub radar" section
  because they are noisy compared with posts and papers.
