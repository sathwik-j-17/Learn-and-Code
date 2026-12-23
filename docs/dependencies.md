# Dependencies & integration map

This document lists **current** runtime dependencies and **planned** ones by version so engineers can estimate work and avoid surprise vendors.

## Current (V1 skeleton)

### Backend (`backend/pyproject.toml`)

| Package | Role |
|---|---|
| `fastapi`, `uvicorn` | HTTP API |
| `pydantic`, `pydantic-settings` | Settings + schemas |
| `beanie`, `motor` | MongoDB ODM/async driver |
| `httpx` | Outbound HTTP (LLM + live collectors + article fetch) |
| `apscheduler` (3.x) | Periodic ingest inside the API process |
| `argon2-cffi` | Argon2id password hashing (V2 Layer-1 auth) |
| `PyJWT` | Sign/verify short-lived access JWTs (V2 Layer-1 auth) |
| `python-dotenv` | Local env loading |
| `pytest`, `pytest-asyncio`, `ruff` | Dev/test/lint |

### Frontend (`frontend/package.json`)

| Package | Role |
|---|---|
| `react`, `react-dom` | UI |
| `vite`, TypeScript | Build |
| `vitest`, Testing Library, `jsdom` | Tests |

### Infrastructure

| System | Role |
|---|---|
| MongoDB 7 (`docker-compose.yml`) | Primary datastore |
| Hugging Face Inference Providers router | Default live LLM for on-open summaries and chat (`google/gemma-3-4b-it`, key `HF_TOKEN`) |
| Groq OpenAI-compatible API | Fallback LLM (`openai/gpt-oss-20b`, key `GROQ_API_KEY`) |
| Gemini embeddings (optional) | Meaning-based search (`gemini-embedding-001`, 256 dimensions, free tier, key `GEMINI_API_KEY`); see docs/search.md |
| GitHub Actions | CI: backend ruff + pytest, frontend lint + test + build |

### External sources (live, verified Dec 2026)

| Source | Endpoint | Auth | Limits / notes |
|---|---|---|---|
| HF Daily Papers | `https://huggingface.co/api/daily_papers` | None (`HF_TOKEN` optional) | Hub API 500 req / 5 min anonymous |
| HF blog | `https://huggingface.co/blog/feed.xml` | None | Title/link/date only; body fetched on open |
| HF trending models / datasets / Spaces | `https://huggingface.co/api/{models,datasets,spaces}?sort=trendingScore` | None | `sort=trending` is invalid; "Hub radar" section |
| arXiv | `https://export.arxiv.org/api/query` (HTTPS) | None | ToU: ≤ 1 request / 3 s, enforced by a shared gate |
| Hacker News | `https://hn.algolia.com/api/v1/search` | None | 10,000 req / hour / IP |
| GitHub | `https://api.github.com/search/repositories` | `GITHUB_TOKEN` optional | 10 search req / min unauthenticated; one query per topic |
| OpenAI News | `https://openai.com/news/rss.xml` | None | |
| Google DeepMind | `https://deepmind.google/blog/rss.xml` | None | Description often empty |
| Google Research | `https://research.google/blog/rss/` | None | Mixed topics; AI keyword gate |
| Meta Engineering | `https://engineering.fb.com/feed/` | None | Mixed topics; AI keyword gate (Meta AI blog has no RSS) |
| Anthropic news | HTML only | None | Still a stub (no RSS; fragile HTML) |

---

## Planned by version

### V2 — Auth & personalization

| Dependency | Purpose | Notes |
|---|---|---|
| `argon2-cffi` | Password hashing (Argon2id) | In use for Layer-1 (ADR 0003) |
| `PyJWT` | Access JWTs (`HS256`) | Layer-1; refresh stays opaque and DB-backed |
| Email provider (Resend/SES/Postmark) | Password reset | Deferred past Layer-1 |
| Optional OAuth (Google/GitHub) | Social login | Not required for V2 exit |

### V3 — Minimal app

| Dependency | Purpose |
|---|---|
| Vite PWA plugin / Workbox | Service worker + manifest |
| Web Push + VAPID keys | Browser push |
| `web-push` or Python webpush client | Send notifications |
| Optional Expo / React Native | Native wrapper later |

### V4 — Instagram & UGC

| Dependency | Purpose | Risk |
|---|---|---|
| Meta Instagram Graph API | Inbound brand account (Phase B) | App review, permissions |
| oEmbed / metadata fetch | Reel paste enrichment | Limited fields |
| Optional transcript vendor | Audio → text | Cost + ToS |
| Object storage (S3/R2) | Thumbnail cache | Optional |
| Moderated UGC storage | Posts/reports | Abuse |

**Legal gate:** do not add HTML scraping of Instagram without ADR + counsel.

### V5 — Research & chat

| Dependency | Purpose |
|---|---|
| arXiv API | Paper intake |
| HF Daily Papers API | Paper signal |
| Embedding model API | Chunk vectors |
| Vector store (Atlas Vector / Qdrant / pgvector / Chroma) | Similarity search |
| Optional `pymupdf` / Docling | PDF parse |
| SSE support | Streaming chat |

### V6 — Trends & companion

| Dependency | Purpose |
|---|---|
| Batch scheduler / workers | Trend + briefing jobs |
| Email provider | Digests |
| Optional WhatsApp Business API | Briefing channel |
| Clustering libs or LLM labeling | Topic clusters |

### V7 — Scale

| Dependency | Purpose |
|---|---|
| Redis | Cache (+ optional queue) |
| SQS / Rabbit / ARQ / Celery / Dramatiq | Job queue |
| OpenTelemetry + metrics backend | Observability |
| Multi-instance hosting | API/workers |
| S3-compatible storage | Media + artifacts |

---

## LLM provider matrix

| Provider | Base URL | Example models | Used for |
|---|---|---|---|
| HF Inference router (default) | `https://router.huggingface.co/v1` | `google/gemma-3-4b-it` ($0.05 / $0.10 per 1M) | On-open summary, chat |
| Groq (fallback) | `https://api.groq.com/openai/v1` | `openai/gpt-oss-20b` ($0.17 / $0.36 per 1M) | Fallback summary, chat |
| OpenAI | `https://api.openai.com/v1` | `gpt-4o-mini`, … | Alternative |
| OpenRouter | vendor URL | many | Alternative |
| Mock | n/a | `mock` | Tests / offline |

Env knobs: `USE_MOCK_LLM`, `LLM_PROVIDER` (`mock` / `hf_router` / `groq` / `openai_compatible`), `LLM_FALLBACK_PROVIDER`, `HF_TOKEN`, `HF_MODEL`, `GROQ_API_KEY`, `GROQ_MODEL`, `LLM_API_KEY`, `LLM_BASE_URL`, `LLM_MODEL`, and `*_PRICE_INPUT_PER_M` / `*_PRICE_OUTPUT_PER_M` for cost estimates.

---

## Missing pieces to plan for (often forgotten)

Add these when the matching version starts — do not discover them mid-launch:

| Gap | When | Why |
|---|---|---|
| SSRF protection on URL fetchers | V1 live collectors / V4 paste | Block metadata IPs, localhost |
| robots/ToS review | Every new scraper | Legal + IP blocks |
| Content moderation / abuse | V4+ | UGC + chat |
| Privacy policy + data deletion | V2 accounts, V4 Meta | Compliance |
| Prompt/eval harness | V1+ | Summary quality regressions |
| Feature flags | V2+ | Safe rollouts |
| Rate limiting | V2 auth, V4 intake, V5 chat | Cost + abuse |
| Backup/restore drill | V7 (earlier if prod data) | Durability |
| i18n | Optional later | Not required for V1–V3 |
| Admin audit log | V2 roles | Safety |
| Idempotency keys | V4 jobs, V7 workers | Exactly-once-ish explains |

---

## Version ↔ dependency checklist (for PR authors)

When you start a version, update this file if you introduce a new vendor, then add:

1. `.env.example` keys
2. Architecture note / ADR if sticky
3. Failure mode (what happens when vendor is down)
4. Cost estimate (esp. LLM + embeddings + transcript APIs)
