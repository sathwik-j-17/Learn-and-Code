# Dependencies & integration map

This document lists **current** runtime dependencies and **planned** ones by version so engineers can estimate work and avoid surprise vendors.

## Current (V1 skeleton)

### Backend (`backend/pyproject.toml`)

| Package | Role |
|---|---|
| `fastapi`, `uvicorn` | HTTP API |
| `pydantic`, `pydantic-settings` | Settings + schemas |
| `beanie`, `motor` | MongoDB ODM/async driver |
| `httpx` | Outbound HTTP (LLM + future collectors) |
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
| Groq OpenAI-compatible API | Live LLM explanations (`LLM_BASE_URL=https://api.groq.com/openai/v1`) |

### External sources (V1 targets)

| Source | Protocol | Auth |
|---|---|---|
| OpenAI blog | RSS | None |
| Anthropic news | HTML | None (fragile) |
| Hacker News | Algolia HTTP API | None |
| GitHub Trending | HTML / mirror | None (ToS careful) |

---

## Planned by version

### V2 — Auth & personalization

| Dependency | Purpose | Notes |
|---|---|---|
| JWT lib (`PyJWT` / `python-jose`) | Access tokens | Prefer well-maintained JWT + explicit algorithms |
| Argon2/bcrypt (`pwdlib`/`passlib`/`argon2-cffi`) | Password hashing | Argon2id preferred |
| Email provider (Resend/SES/Postmark) | Password reset | Can defer to V2.1 |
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
| Groq (current default) | `https://api.groq.com/openai/v1` | `openai/gpt-oss-120b`, `qwen/qwen3.8-27b` | Explain, later chat |
| OpenAI | `https://api.openai.com/v1` | `gpt-4o-mini`, … | Alternative |
| OpenRouter | vendor URL | many | Alternative |
| Mock | n/a | `mock` | Tests / offline |

Env knobs: `USE_MOCK_LLM`, `LLM_PROVIDER`, `LLM_API_KEY`, `LLM_BASE_URL`, `LLM_MODEL`.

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
