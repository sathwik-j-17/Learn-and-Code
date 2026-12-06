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
      application/         use cases (ingest, list feed)
      adapters/            collectors, llm, persistence, ranking
      api/v1/              HTTP routes + schemas
      core/                settings, logging, container, database
    tests/
    scripts/               smoke helpers
  frontend/
    src/
      api/                 HTTP client
      components/          cards, feed, detail
      pages/               HomePage
      types/               DTOs
  docker-compose.yml       MongoDB
```

## Current request / pipeline paths

### Read feed

```text
frontend HomePage
  → GET /api/v1/feed
  → api/v1/routes.get_feed
  → application/list_feed.ListFeed
  → DiscoveryRepository + Ranker
```

### Run pipeline

```text
POST /api/v1/pipeline/run
  → application/ingest.RunIngest
  → Collector(s) → RawItemRepository
  → LlmClient.explain
  → DiscoveryRepository.save
  → Ranker.score
```

## Where to extend by version

| Version | Prefer touching | Avoid |
|---|---|---|
| V1 live collectors | `adapters/collectors/*`, tests with fixtures | Putting HTTP scrape code in routers |
| V2 auth | new `domain` user types, `application/auth`, `adapters/persistence/users`, `api/v1/auth` | Checking passwords inside React only |
| V2 personalization | `adapters/ranking` + user state repo | Hardcoding user ids in collectors |
| V3 PWA | `frontend/` manifest/SW, optional devices API | Duplicating ranking in the service worker |
| V4 reel/UGC | new ports `ReelExtractor`, `ExplainSubmission`, moderation use cases | Scraping IG inside LLM client |
| V5 chat/RAG | `application/chat`, embeddings + vector adapters | Calling vector DB from React |
| V6 trends | batch workers + `application/trends` | Computing clusters inside `GET /feed` |
| V7 scale | `JobEnqueuer` port, workers package | Long LLM calls on API event loop |

## Ports to add (planned)

| Port | Version | Responsibility |
|---|---|---|
| `UserRepository` | V2 | Users + prefs |
| `TokenService` | V2 | JWT/session |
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
| Collectors | Fixture HTML/JSON; optional live probes marked manual |
| Frontend | Vitest component tests; Playwright later for E2E |

## Configuration map

| Env | Used by |
|---|---|
| `MONGODB_URI`, `MONGODB_DB` | persistence |
| `USE_MOCK_LLM`, `LLM_PROVIDER`, `LLM_API_KEY`, `LLM_BASE_URL`, `LLM_MODEL` | LLM factory |
| `VITE_API_URL` | frontend client |
| Future: `JWT_SECRET`, `VAPID_*`, `REDIS_URL`, `META_*` | V2+ |

Keep secrets in `.env` only; document keys in `.env.example` and [dependencies.md](../dependencies.md).
