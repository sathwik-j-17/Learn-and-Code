# AI Knowledge Radar

Personal AI research and technology analyst: discover what matters in Generative AI, explain it in plain language, and go deeper only when you want to.

> Know what is happening in AI, understand why it matters, and go deeper only when you want to.

## Status

**Initial skeleton** — stub collectors, mock LLM, ranked feed API, and a minimal React discovery UI. Real source collectors come next.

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

Seed the feed with stub data:

```bash
curl -X POST http://localhost:8000/api/v1/pipeline/run
curl http://localhost:8000/api/v1/feed
```

### 4. Frontend

```bash
cd frontend
npm install
npm test
npm run dev
```

Open http://localhost:5173 — use **Run stub pipeline** to populate the feed.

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
| `mock` | Local skeleton; no API spend |
| `openai_compatible` | Groq, OpenAI, OpenRouter, xAI, etc. |

Default live config uses **Groq**:

- `LLM_BASE_URL=https://api.groq.com/openai/v1`
- `LLM_MODEL=openai/gpt-oss-120b`

## Design principles

- Signal over noise; finite ranked feed
- Grounded summaries (no invented facts)
- Raw source data separate from generated explanations
- SOLID boundaries: ports inward, adapters outward

## License

Proprietary / unlicensed for now — add a license before publishing.
