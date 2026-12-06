# V1 — Discovery core

**Status:** `skeleton` (runnable stubs; live collectors incomplete)  
**Owners:** backend + frontend  
**Related:** [roadmap](../roadmap.md), [architecture](../architecture.md), [product overview](../../ai_knowledge_radar_project_overview.md)

## 1. Problem & goals

Generative AI moves too fast for individuals to monitor GitHub, lab blogs, HN, and communities manually. V1 proves we can:

1. Collect from a small set of high-signal sources
2. Compress into grounded, structured explanations
3. Present a finite ranked feed with progressive depth

## 2. User stories

- As a developer, I open the app and scan today’s important AI developments in under 5 minutes.
- As a reader, I see a 30-second summary first, then open explanation / deep dive / source only if interested.
- As an operator, I can trigger or schedule a pipeline run and see per-source success/failure.

## 3. Functional requirements

### 3.1 Sources (V1 set)

| Source | Access | Notes |
|---|---|---|
| GitHub Trending | HTML scrape or maintained mirror + README | Filter to AI-related |
| OpenAI Blog | Official RSS | First-party |
| Anthropic News | HTML list (no official RSS) | Adapter required |
| Hacker News | Algolia API + AI keyword search | Prefer JSON over HTML |

### 3.2 Pipeline

1. Collect → normalize to `CollectedItem`
2. Dedupe by content hash / canonical URL
3. Extract text (source-aware)
4. LLM structured explanation (grounded; uncertainty explicit)
5. Persist `RawItem` + `Discovery`
6. Rank and serve feed

### 3.3 Summary schema (required fields)

- title, summary_30s, problem, how_it_works, why_it_matters, who_should_care
- category, deep_dive, uncertainty_notes
- relevance_score, model, prompt_version
- source_links

### 3.4 Feed UX

- Scannable cards: title, source, category, 30s summary, why it matters
- Detail: progressive sections + original source link
- Finite list (default limit, not infinite doom-scroll)

### 3.5 APIs (current)

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | Liveness + LLM config flags |
| GET | `/api/v1/feed` | Ranked discoveries |
| GET | `/api/v1/discoveries/{id}` | Detail |
| POST | `/api/v1/pipeline/run` | Manual ingest (dev/ops) |

## 4. Non-functional

- Grounding: do not invent facts not present in extract
- Isolate collector failures (one source must not abort all)
- Cost: mock LLM for tests; Groq/OpenAI-compatible for live
- Tests without Mongo via in-memory repos

## 5. Data model (current)

### RawItem

`id`, `source_name`, `source_type`, `title`, `url`, `extracted_content`, `content_hash`, `processing_status`, `collected_at`, `published_at`, `external_id`

### Discovery

Linked to `raw_item_id`; stores generated fields + `rank_score` + provenance (`model`, `prompt_version`)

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

- [ ] Replace stub collectors with live adapters + tests (fixtures + optional live probes)
- [ ] Anthropic HTML adapter with CSS/selectors behind a port
- [ ] HN Algolia front_page + AI keyword search; optional comment tree
- [ ] GitHub trending scrape + README fetch; AI relevance gate
- [ ] Scheduler (APScheduler or worker) with configurable interval
- [ ] Source health logging (status, latency, empty/stale)
- [ ] Soft title-similarity merge / corroboration count (optional V1.1)
- [ ] Frontend empty/error states for API down
- [ ] Operator docs for `.env` and pipeline ops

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
