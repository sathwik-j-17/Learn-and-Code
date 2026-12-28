# Code map (current → future)

Helps engineers find the right place to change code without breaking layer boundaries.

## Repository layout

```text
Ai_newsletter/
  README.md
  ai_knowledge_radar_project_overview.md
  research/
  docs/                    ← you are here (product + engineering docs)
  backend/
    app/
      domain/              entities, enums, ports, hashing
      application/         use cases (ingest, list feed, summarize, chat, chat threads, chat context)
      adapters/            collectors, llm, persistence, ranking
      api/v1/              HTTP routes + schemas
      core/                settings, logging, container, database
    tests/
    scripts/               smoke helpers
  frontend/
    src/
      api/                 HTTP client
      components/          cards, feed, detail
      pages/               HomePage, ChatsPage
      types/               DTOs
  docker-compose.yml       MongoDB
```

## Current request / pipeline paths

### Read feed

```text
frontend HomePage (session cookie required)
  → GET /api/v1/feed
  → api/v1/routes.get_feed
  → application/list_feed.ListFeed
  → RawItemRepository + Ranker (no LLM)
  → PersonalRanker nudges scores with this user's thumbs, then per-source caps
  → application/item_state.ItemState adds bookmarked + feedback
```

### Save or vote on an item

```text
frontend ItemActions / useItemActions
  → /api/v1/me/bookmarks or /api/v1/me/items/{id}/feedback
  → api/v1/me.py
  → application/bookmarks.Bookmarks or application/feedback.Feedback
  → adapters/persistence/personal.py (bookmarks, item_feedback)
```

### Open an item (summary on demand)

```text
frontend DiscoveryDetail
  → POST /api/v1/items/{id}/summarize
  → application/summarize.SummarizeItem
  → DiscoveryRepository (cache) → application/grounding.ensure_article_text
  → LlmClient.explain (adapters/llm: HF router → Groq → mock)
  → DiscoveryRepository.save
```

### Chat with this post or the library

```text
frontend ChatPane / AskPanel / ChatsPage
  → POST /api/v1/chat/threads/{id}/messages  (adapters/ratelimit)
  → application/chat_threads.ChatThreads
  → application/chat_context (summary + recent turns) + ChatWithItem or StudyChat
  → persist one turn in chat_threads / chat_turns
```

Legacy `POST /api/v1/chat` and `POST /api/v1/items/{id}/chat` find-or-create the matching thread and append the last user question.

### Ask this paper

```text
frontend Omnibox / HomePage
  → POST /api/v1/ask/paper
  → api/v1/ask.py
  → application/ask_paper.AskPaper
  → application/related.parse_arxiv_query → RawItemRepository.find_by_arxiv_id
  → adapters/collectors/arxiv.fetch_arxiv_by_id (id_list, ARXIV_GATE) → ingest.store_item
  → ChatThreads.create_thread(paper) → SummarizeItem
```

### Ask this concept

```text
frontend Omnibox / HomePage / ConceptPanel
  → POST /api/v1/ask/concept
  → api/v1/ask.py
  → application/ask_concept.AskConcept
  → ConceptChat.define: gate_input → LocalSearch → prompts/concept/v1 → finish_answer
  → ChatThreads.start_concept_thread
follow-ups: ChatThreads._generate → ConceptChat.follow_up
```

### Run pipeline

```text
core/scheduler (APScheduler) or POST /api/v1/pipeline/run (X-Pipeline-Token)
  → AppContainer.run_ingest_exclusive
  → application/ingest.RunIngest
  → Collector(s) (adapters/collectors) → RawItemRepository
```

## Where to extend by version

| Version | Prefer touching | Avoid |
|---|---|---|
| V1 live collectors | `adapters/collectors/*` (+ `LIVE_SOURCES` in `__init__.py`), fixtures in `tests/fixtures/` | Putting HTTP scrape code in routers |
| V2 auth | `domain/user.py`, `application/auth.py`, `adapters/auth/`, `adapters/persistence/users.py`, `api/v1/auth.py`, `frontend/src/auth/` | Checking passwords inside React only; JWT in localStorage |
| V2 personalization | `adapters/ranking` + user state repo | Hardcoding user ids in collectors |
| V3 PWA | `frontend/` manifest/SW, optional devices API | Duplicating ranking in the service worker |
| V4 reel/UGC | new ports `ReelExtractor`, `ExplainSubmission`, moderation use cases | Scraping IG inside LLM client |
| V5 chat/RAG | extend `application/chat` (per-post chat exists), embeddings + vector adapters | Calling vector DB from React |
| V6 trends | batch workers + `application/trends` | Computing clusters inside `GET /feed` |
| V7 scale | `JobEnqueuer` port, workers package | Long LLM calls on API event loop |

## Ports to add (planned)

| Port | Version | Responsibility |
|---|---|---|
| `UserRepository` | V2 | Users + prefs |
| `RefreshTokenRepository` | V2 | Opaque refresh-token hashes; atomic consume |
| `TokenService` | V2 | Issue/verify access JWT |
| `PasswordHasher` | V2 | Argon2id hash/verify |
| `RefreshTokenCodec` | V2 | Mint and hash opaque refresh tokens |
| `DeviceRepository` | V3 | Push subscriptions |
| `ReelExtractor` | V4 | Media metadata/transcript |
| `ModerationService` | V4 | Approve/hide/report |
| `Embedder` | V5 | Vectorize text |
| `ChunkRepository` | V5 | Similarity search |
| `PaperIngestor` | V5 | arXiv/HF intake |
| `JobEnqueuer` | V4/V7 | Async work |
| `TrendRepository` | V6 | Topic snapshots |
| `BriefingGenerator` | V6 | Personalized briefs |

## Testing map

| Layer | How |
|---|---|
| Domain/ranking | Pure unit tests |
| Use cases | In-memory repos + mock LLM |
| API | FastAPI + httpx ASGITransport |
| Collectors | Saved real responses in `tests/fixtures/`; live probe: `scripts/smoke_collectors.py` |
| Frontend | Vitest component tests; Playwright later for E2E |

## Configuration map

| Env | Used by |
|---|---|
| `MONGODB_URI`, `MONGODB_DB` | persistence |
| `USE_MOCK_LLM`, `LLM_PROVIDER`, `LLM_FALLBACK_PROVIDER`, `HF_TOKEN`, `HF_MODEL`, `GROQ_API_KEY`, `GROQ_MODEL`, `LLM_API_KEY`, `LLM_BASE_URL`, `LLM_MODEL`, `*_PRICE_*_PER_M` | LLM factory + cost estimates |
| `COLLECTOR_MODE`, `ENABLED_SOURCES`, `SOURCE_ITEM_LIMIT`, `HTTP_TIMEOUT_SECONDS`, `GITHUB_TOKEN`, `HN_*`, `ARXIV_CATEGORIES`, `GITHUB_*` | collectors |
| `SCHEDULER_ENABLED`, `INGEST_INTERVAL_MINUTES`, `PIPELINE_TOKEN` | ops |
| `CHAT_RATE_LIMIT_*`, `SUMMARY_RATE_LIMIT_PER_MINUTE`, `TRUST_PROXY_HEADERS`, `FEED_MAX_PER_SOURCE`, `ARTICLE_FETCH_*` | API guards / feed |
| `VITE_API_URL` | frontend client |
| `APP_ENV`, `JWT_SECRET`, `JWT_ACCESS_TTL_MINUTES`, `REFRESH_TTL_DAYS`, `ACCESS_COOKIE_NAME`, `REFRESH_COOKIE_NAME`, `SESSION_COOKIE_SECURE`, `AUTH_RATE_LIMIT_PER_MINUTE`, `AUTH_REFRESH_RATE_LIMIT_PER_MINUTE`, `REFRESH_REUSE_GRACE_SECONDS`, `AUTH_PASSWORD_MIN_LENGTH` | V2 Layer-1 auth |
| Future: `VAPID_*`, `REDIS_URL`, `META_*` | V3+ |

Keep secrets in `.env` only; document keys in `.env.example` and [dependencies.md](../dependencies.md).
