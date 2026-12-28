# AI Knowledge Radar

Personal AI research and technology analyst: discover what matters in Generative AI, explain it in plain language, and go deeper only when you want to.

> Know what is happening in AI, understand why it matters, and go deeper only when you want to.

## Status

**V1 in progress** — live open sources (Hugging Face, arXiv, Hacker News, GitHub, lab RSS), a ranked **raw** feed with no LLM at ingest, a plain-language summary generated the first time an item is opened (then cached), and "chat with this post". See [ADR 0002](./docs/adr/0002-raw-feed-lazy-summaries.md).

How it spends tokens:

- **Ingest:** never calls an LLM. Collect → dedupe → store raw items.
- **Feed:** ranked with cheap signals (freshness, source tier, engagement, keyword AI relevance); cards show the source's own text.
- **Open an item:** one LLM call, cached per item (HF router `google/gemma-3-4b-it`, Groq `openai/gpt-oss-20b` fallback; about $0.0001–0.0002 per summary).
- **Chat:** grounded in that post's text only, rate-limited per client.
- **Accounts:** register or log in to use the feed, search, summaries and chat. See [ADR 0004](./docs/adr/0004-product-routes-require-session.md).
- **Saved and thumbs:** each reader has a private Saved list and thumbs up/down that slightly nudge their own feed. See [ADR 0006](./docs/adr/0006-private-bookmarks-and-feedback.md).
- **Ask this paper / concept:** paste an arXiv id or URL in the search box to open its summary and a saved chat, or type a short concept for a cited definition and related items. See [ADR 0007](./docs/adr/0007-ask-paper-and-concept.md).

## Quick start

### Prerequisites

- Python 3.10+ (3.12 recommended)
- [uv](https://docs.astral.sh/uv/)
- Node.js 20+
- MongoDB 7 (via Docker Compose, or any local URI)

### 1. Environment

```bash
cp .env.example .env
# Optional: also copy VITE_API_URL into frontend/.env.local
```

### 2. Database

```bash
docker compose up -d
```

If Docker is unavailable, set `MONGODB_URI` in `.env` to a reachable MongoDB instance.

### 3. Backend

```bash
cd backend
uv sync --extra dev
uv run pytest
uv run ruff check app tests
uv run uvicorn app.main:app --reload --app-dir .
```

API docs: http://localhost:8000/docs

Collect from the live sources (no LLM spend), then register and read the feed with the session cookies:

```bash
curl -X POST http://localhost:8000/api/v1/pipeline/run      # add -H "X-Pipeline-Token: ..." if PIPELINE_TOKEN is set
curl -c cookies.txt -X POST http://localhost:8000/api/v1/auth/register \
  -H 'Content-Type: application/json' -H 'Origin: http://localhost:8000' \
  -d '{"email":"you@example.com","password":"long-enough-password","display_name":"You"}'
curl -b cookies.txt "http://localhost:8000/api/v1/feed?section=news"
curl -b cookies.txt "http://localhost:8000/api/v1/feed?section=hub"        # trending HF models / datasets / Spaces
curl -b cookies.txt -X POST http://localhost:8000/api/v1/items/<id>/summarize
curl -b cookies.txt -X POST http://localhost:8000/api/v1/items/<id>/chat -H 'Content-Type: application/json' \
  -d '{"messages":[{"role":"user","content":"What is new here?"}]}'
```

Offline? Set `COLLECTOR_MODE=stub` to use the four built-in sample items. Set `SCHEDULER_ENABLED=true` to collect every `INGEST_INTERVAL_MINUTES`.

### 4. Frontend

```bash
cd frontend
npm install
npm test
npm run dev
```

Open http://localhost:5173 — to collect, open it once as http://localhost:5173/?operator=1 and press **Refresh sources** (visitors do not see that button); then open any card to generate its summary, or use **Ask AI**.

## Monorepo layout

```text
backend/     FastAPI app (domain → application → adapters → api)
frontend/    React + Vite discovery feed
docs/        Architecture, NFRs, ADRs
research/    Competitive and pipeline research
```

## Documentation

Engineers: start at **[docs/README.md](./docs/README.md)** (reading order).

| Doc | Purpose |
|---|---|
| [End goal / final product](./docs/vision-end-state.md) | What “done” looks like |
| [SOW & MVP](./docs/sow-mvp.md) | Statement of Work, MVP in/out, acceptance |
| [Initial requirements](./docs/requirements.md) | FR/NFR baseline for alignment |
| [Concept & app flows](./docs/app-flow.md) | User journeys + system pipelines |
| [Roadmap](./docs/roadmap.md) | V1–V7 plan |
| [Feature specs](./docs/features/README.md) | Detailed requirements per version |
| [Contributing](./docs/contributing.md) | How to ship changes safely |
| [Dependencies](./docs/dependencies.md) | Current + planned vendors/libs |
| [Code map](./docs/engineering/code-map.md) | Where to extend the codebase |
| [Product overview](./ai_knowledge_radar_project_overview.md) | Original vision & principles |
| [Research findings](./research/v1_research_findings.md) | Competitor and pipeline research |
| [Architecture](./docs/architecture.md) | Layers, entities, data flow |
| [NFRs](./docs/nfrs.md) | Reliability, security, cost, testability |
| [Backend README](./backend/README.md) | Backend install / run / test |
| [Frontend README](./frontend/README.md) | Frontend install / run / test |

## LLM providers

| `LLM_PROVIDER` | When to use |
|---|---|
| `mock` | Default; no keys, no spend (also used automatically when no key is set) |
| `hf_router` | Hugging Face Inference Providers router, `HF_MODEL=google/gemma-3-4b-it`, key `HF_TOKEN` |
| `groq` | Groq, `GROQ_MODEL=openai/gpt-oss-20b`, key `GROQ_API_KEY` (default fallback) |
| `openai_compatible` | Any other endpoint via `LLM_BASE_URL` / `LLM_API_KEY` / `LLM_MODEL` |

Recommended live config:

```env
USE_MOCK_LLM=false
LLM_PROVIDER=hf_router
LLM_FALLBACK_PROVIDER=groq
HF_TOKEN=hf_...        # needs "Make calls to Inference Providers"
GROQ_API_KEY=gsk_...   # optional fallback
PIPELINE_TOKEN=<random secret>
```

Check a key with `uv run python scripts/smoke_llm.py --provider hf_router` (from `backend/`). LLM usage and estimated cost: `GET /api/v1/ops/usage`.

## CI

GitHub Actions (`.github/workflows/ci.yml`) runs backend `ruff` + `pytest` and frontend lint, tests and `tsc`/Vite build on every pull request. Tests need no secrets and no network.

## Design principles

- Signal over noise; finite ranked feed
- Grounded summaries (no invented facts)
- Raw source data separate from generated explanations
- SOLID boundaries: ports inward, adapters outward

## License

Proprietary / unlicensed for now — add a license before publishing.
