# V1 — Discovery core

**Status:** `in progress` (live collectors, raw feed, summary on open, chat; see [ADR 0002](../adr/0002-raw-feed-lazy-summaries.md))  
**Owners:** backend + frontend  
**Related:** [roadmap](../roadmap.md), [architecture](../architecture.md), [product overview](../../ai_knowledge_radar_project_overview.md)

## 1. Problem & goals

Generative AI moves too fast for individuals to monitor GitHub, lab blogs, HN, and communities manually. V1 proves we can:

1. Collect from a small set of high-signal, open sources
2. Present a finite ranked feed of raw items (no LLM spend to build it)
3. Compress an item into a grounded, structured explanation when a reader opens it, and let them chat with that post

## 2. User stories

- As a developer, I open the app and scan today’s important AI developments in under 5 minutes.
- As a reader, I see a 30-second summary first, then open explanation / deep dive / source only if interested.
- As an operator, I can trigger or schedule a pipeline run and see per-source success/failure.

## 3. Functional requirements

### 3.1 Sources (V1 set)

| Source | Access | Notes |
|---|---|---|
| HF Daily Papers | `huggingface.co/api/daily_papers` | Abstract + upvotes |
| HF blog | RSS | Title only; body fetched on open |
| HF trending models / datasets / Spaces | Hub API `sort=trendingScore` | "Hub radar" section |
| arXiv (cs.AI, cs.LG, cs.CL) | Atom API over HTTPS | ≤ 1 request / 3 s |
| Hacker News | Algolia API, AI title queries, min points | Keyword AI gate |
| GitHub | Search API, one query per topic | Replaces Trending scrape |
| OpenAI News, Google DeepMind, Google Research, Meta Engineering | RSS | AI gate on mixed-topic feeds |
| Anthropic News | HTML list (no official RSS) | Still a stub; adapter pending |

### 3.2 Pipeline

Ingest (scheduler or protected manual trigger), **no LLM**:

1. Collect → normalize to `CollectedItem` (extractive text + metrics)
2. Dedupe by content hash / canonical URL; refresh metrics on duplicates
3. Persist `RawItem` (`processing_status=collected`)

Read:

4. Rank raw items with cheap signals and serve the feed
5. On first open: fetch the article body if the extract is thin, generate the structured explanation (grounded; uncertainty explicit), cache it as a `Discovery`
6. Chat with the post, grounded in its text, rate-limited

### 3.3 Summary schema (required fields)

Layered card (prompt `summary/v4`):

- title, summary_30s (the TL;DR), kind, key_points (3), use_it_if, facts, level, tags
- uncertainty_notes (the model's "not stated"), category (from the type), relevance_score
- model, prompt_version, source_links
- deep_dive: empty until the reader presses **Go deeper** (`POST /api/v1/items/{id}/deep-dive`, prompt `deep_dive/v1`)
- problem, how_it_works, why_it_matters, who_should_care: v3 only, empty for v4 results

Facts the item's own data proves (stars, upvotes, authors, code link...) are added by the app and win over what the model wrote.

### 3.4 Feed UX

- Scannable cards: type, source, age, popularity, read time, a one-line TL;DR and up to 3 tags, all from rules (no AI call). The "Summary ready" badge is gone; **Expand** opens the summary.
- Type chips instead of tabs: All (news, papers, repos, discussions), Papers, Models (the Hub radar: trending HF repos), Repos, News. `GET /api/v1/feed?kind=` filters by type.
- One search-or-ask box in a sticky header; an Ask AI panel on the right (library scope, or the opened post with a Summary | Ask AI tab bar), a bottom sheet on phones
- Detail: loading state → progressive sections → "Ask AI about this post" → original source link
- Finite list (default limit, per-source cap, not infinite doom-scroll)

### 3.5 APIs (current)

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | Liveness, LLM chain, sources, scheduler |
| GET | `/api/v1/feed?section=news\|hub&limit=` | Ranked raw items (no LLM) |
| GET | `/api/v1/items/{id}` | Raw item + cached summary if any (never generates) |
| POST | `/api/v1/items/{id}/summarize` | Generate once and cache; returns `cached` flag |
| POST | `/api/v1/items/{id}/deep-dive` | Longer text, generated only on request and cached on the summary (409 until summarised) |
| POST | `/api/v1/items/{id}/chat` | Chat with this post (`{messages:[...]}`), rate-limited |
| GET | `/api/v1/discoveries/{id}` | Cached summary by its own id (compat) |
| POST | `/api/v1/pipeline/run` | Ingest now; `X-Pipeline-Token` when `PIPELINE_TOKEN` is set |
| GET | `/api/v1/ops/usage` | LLM calls, tokens, estimated cost; same token |

## 4. Non-functional

- Grounding: do not invent facts not present in extract
- Isolate collector failures (one source must not abort all)
- Cost: no LLM at ingest; summary once per item; chat and summary misses rate-limited; every LLM call logged with tokens and estimated cost; mock LLM for tests
- Tests without Mongo via in-memory repos

## 5. Data model (current)

### RawItem

`id`, `source_name`, `source_type`, `title`, `url`, `canonical_url`, `extracted_content`, `full_text` (lazy), `content_hash`, `processing_status`, `collected_at`, `published_at`, `external_id`, `metrics`, `tags`, `extra`

### Discovery (summary cache)

Linked to `raw_item_id`; stores generated fields + provenance (`model`, `prompt_version`, `content_hash`) + `provider`, `input_tokens`, `output_tokens`, `cost_usd`

## 6. Implementation map (today)

| Concern | Location |
|---|---|
| Ports | `backend/app/domain/ports.py` |
| Ingest use case | `backend/app/application/ingest.py` |
| Collectors | `backend/app/adapters/collectors/` |
| LLM | `backend/app/adapters/llm/` |
| Ranking | `backend/app/adapters/ranking/composite.py` |
| Mongo / memory repos | `backend/app/adapters/persistence/` |
| HTTP | `backend/app/api/v1/routes.py` |
| UI | `frontend/src/pages/HomePage.tsx`, `components/` |

## 7. Remaining work checklist

- [x] Replace stub collectors with live adapters + tests (fixtures + `scripts/smoke_collectors.py`)
- [ ] Anthropic HTML adapter with CSS/selectors behind a port
- [x] HN Algolia AI keyword search (title-matched, min points); comment tree still optional
- [x] GitHub Search API per topic instead of the Trending scrape; AI relevance gate
- [x] Scheduler (APScheduler) with configurable interval
- [x] Source health logging (per-source counts, errors, duration)
- [ ] Soft title-similarity merge / corroboration count (optional V1.1)
- [x] Frontend empty/error states (feed, summary retry, chat limits)
- [x] Operator docs for `.env` and pipeline ops (README, `.env.example`)

## 8. Acceptance / exit criteria

- [ ] All four sources produce real items in a 24h window (when sources publish)
- [ ] Duplicate URL does not create duplicate discoveries
- [ ] Feed returns ≤ N items ranked by composite score
- [ ] Spot-check: summaries cite only extract-supported claims
- [ ] `uv run pytest` and `npm test` pass in CI
- [ ] README quick start works on a clean machine

## 9. Out of scope (V1)

- Auth, personalization, UGC, Instagram, chatbot, papers at scale, push, multi-region

## 10. Open questions

- Prefer self-hosted GitHub trending scrape vs third-party mirror?
- Minimum engagement thresholds for HN items?
