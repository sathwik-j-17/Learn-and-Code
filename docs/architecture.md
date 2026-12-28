# Architecture

## Purpose

AI Knowledge Radar discovers Generative AI developments from open sources, presents a finite ranked feed of **raw** items (title, source, extractive snippet, link), and only spends LLM tokens when a reader opens an item: a plain-language explanation is generated once and cached, and the reader can chat with that post. See [ADR 0002](./adr/0002-raw-feed-lazy-summaries.md).

## Layered design

Dependency rule: **outer layers depend inward**. Domain has no FastAPI/Mongo/HTTP imports.

| Layer | Path | Responsibility |
|---|---|---|
| API | `backend/app/api` | HTTP transport, request/response schemas |
| Application | `backend/app/application` | Use cases: ingest, list feed, get item, summarize on open, chat |
| Domain | `backend/app/domain` | Entities, value objects, ports (interfaces) |
| Adapters | `backend/app/adapters` | Collectors, LLM clients, Mongo repos, ranker |
| Core | `backend/app/core` | Settings, logging, app lifespan |

## Data flow

```text
Write path (no LLM)                         Read path

APScheduler / POST /pipeline/run            GET /api/v1/feed
  (X-Pipeline-Token)                          → rank raw items: freshness + source tier
        |                                       + engagement + keyword AI-relevance,
        v                                       capped per source
  Live collectors (HF papers/blog/hub,        → raw cards (extractive snippet)
  arXiv, HN, GitHub, lab RSS)
        |                                   Open item → POST /items/{id}/summarize
        v                                     → cache hit? return it
  Normalize + dedupe (content hash,           → else fetch article body once if thin,
  canonical URL; refresh metrics)               LLM explain (HF router → Groq → mock),
        |                                       save Discovery (+ tokens, cost)
        v
  Persist RawItem (status=collected)        Ask → POST /chat/threads/{id}/messages
                                              → load summary + recent turns for this user
                                              → grounded in the item text (chunked if long)
                                              → persist one chat_turns document
```

### Feed ranking

```text
score = 0.40·freshness(24h half-life) + 0.25·source_tier
      + 0.20·engagement(log-scaled points / upvotes / trendingScore / stars)
      + 0.15·AI-relevance(keywords; 1.0 for AI-native sources)
```

Each reader's own thumbs adjust this score before sorting and the per-source caps (`FEED_MAX_PER_SOURCE`). See [ADR 0006](./adr/0006-private-bookmarks-and-feedback.md).

## Core entities

### RawItem

Original collected material, kept separate from generated text so summaries can be regenerated and audited.

- source name / type
- title, URL, canonical URL
- extracted content (extractive only), lazily fetched `full_text`
- `metrics` (points, upvotes, trending_score, stars, likes, downloads, comments), `tags`, `extra` links
- publication + collection timestamps
- content hash
- processing status (`collected`; `explained` / `failed` describe the on-open summary)

### Discovery (summary cache)

Generated explanation linked to a raw item, created the first time someone opens it.

- TL;DR, 3 key points, use it if, facts, level, tags (summary/v4); older v3 rows carry problem / how it works / why it matters / who should care
- category, deep dive (only when requested), not-stated notes
- model + prompt version + source `content_hash` (the cache key)
- provider, input/output tokens, estimated cost

## Ports (interfaces)

- `Collector` — fetch candidate items from one source
- `LlmClient` — structured explanations and grounded chat replies
- `ArticleFetcher` — readable article text, fetched lazily
- `RawItemRepository` / `DiscoveryRepository` — persistence
- `ChatThreadRepository` / `ChatTurnRepository` — per-user chat history
- `BookmarkRepository` / `FeedbackRepository` — per-user saved items and thumbs
- `Ranker` — score raw items for the feed (no LLM); `PersonalRanker` adds the reader's thumbs nudge

## LLM adapters

| Adapter | Env | Notes |
|---|---|---|
| `MockLlmClient` | `USE_MOCK_LLM=true` / `LLM_PROVIDER=mock`, or no key set | Deterministic explanations and chat |
| `OpenAICompatibleLlmClient` (`hf_router`) | `LLM_PROVIDER=hf_router`, `HF_TOKEN` | HF Inference Providers router, `google/gemma-3-4b-it` |
| `OpenAICompatibleLlmClient` (`groq`) | `LLM_FALLBACK_PROVIDER=groq`, `GROQ_API_KEY` | Fallback, `openai/gpt-oss-20b` |
| `OpenAICompatibleLlmClient` (`openai_compatible`) | `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL` | Any other compatible endpoint |
| `FallbackLlmClient` | primary + fallback both keyed | Tries providers in order |

Every call logs provider, model, tokens, latency and estimated USD cost (`llm_call ...`), and totals are available at `GET /api/v1/ops/usage`.

## Frontend

Vite + React + TypeScript. Talks only to the public REST API (`/api/v1/*`). Cards show raw items filtered by type chips (All, Papers, Models, Repos, News); opening one generates the cached explanation with a loading state, then shows progressive depth. A right-hand Ask AI panel (bottom sheet on phones) answers about the opened post or across the library. `/chats` lists that user’s threads. Conversations are stored per user on the server; the panel and Chats page send only the new question. See [ADR 0005](./adr/0005-server-owned-chat-threads.md). Cards and the detail pane have private save and thumbs controls, and the Saved chip lists the reader's bookmarks. See [ADR 0006](./adr/0006-private-bookmarks-and-feedback.md). The search box offers Ask this paper for an arXiv id or URL and Ask this concept for a short topic. See [ADR 0007](./adr/0007-ask-paper-and-concept.md).

### Auth (V2 Layer-1)

Short-lived JWT access + rotating refresh in HttpOnly cookies; password hashes are Argon2id. See [ADR 0003](./adr/0003-jwt-cookie-auth.md) and [ADR 0004](./adr/0004-product-routes-require-session.md). Register, login, refresh, logout and `/health` stay public. Feed, search, summarize, deep-dive, chat, `/api/v1/ask/*` and `GET /api/v1/me` require a valid access JWT. The SPA shows login until a session is restored.

## Related docs

- [Code map](./code-map.md)
- [Search](./search.md)
- [Chat safety](./safety.md)
- [Product overview](../ai_knowledge_radar_project_overview.md)
- [Research findings](../research/v1_research_findings.md)
- [ADR 0001 — stack choices](./adr/0001-stack-choices.md)
- [ADR 0002 — raw feed, lazy summaries, live sources](./adr/0002-raw-feed-lazy-summaries.md)
- [ADR 0003 — JWT cookie auth](./adr/0003-jwt-cookie-auth.md)
- [ADR 0004 — product routes require a session](./adr/0004-product-routes-require-session.md)
- [ADR 0005 — server-owned chat threads](./adr/0005-server-owned-chat-threads.md)
- [ADR 0006 — private bookmarks and feedback](./adr/0006-private-bookmarks-and-feedback.md)
- [ADR 0007 — ask this paper and ask this concept](./adr/0007-ask-paper-and-concept.md)
