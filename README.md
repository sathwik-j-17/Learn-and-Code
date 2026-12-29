# AI Knowledge Radar

Personal AI research and technology analyst: discover what matters in Generative AI, explain it in plain language, and go deeper only when you want to.

> Know what is happening in AI, understand why it matters, and go deeper only when you want to.

## Status

**V1 in progress** — live open sources (Hugging Face, arXiv, Hacker News, GitHub, lab RSS), a ranked **raw** feed with no LLM at ingest, a plain-language summary generated the first time an item is opened (then cached), and "chat with this post". See [ADR 0002](./docs/adr/0002-raw-feed-lazy-summaries.md).

How it spends tokens:

- **Ingest:** never calls an LLM. Collect → dedupe → store raw items.
- **Feed:** ranked with cheap signals (freshness, source tier, engagement, keyword AI relevance); cards show the source's own text.
- **Open an item:** request and cache a summary through the AI gateway.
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

Set `SCHEDULER_ENABLED=true` to collect every `INGEST_INTERVAL_MINUTES`.

### 4. Frontend

```bash
cd frontend
npm install
npm test
npm run dev
```

Open http://localhost:5173 after the first scheduled collection.

## Monorepo layout

```text
backend/     FastAPI app (domain → application → adapters → api)
frontend/    React + Vite discovery feed
docs/        Architecture, code map, search, chat safety, ADRs
research/    Competitive and pipeline research
```

## Documentation

| Doc | Purpose |
|---|---|
| [Architecture](./docs/architecture.md) | Layers, entities, data flow |
| [Code map](./docs/code-map.md) | Where to extend the codebase |
| [Search](./docs/search.md) | Local, meaning-based and web search |
| [Chat safety](./docs/safety.md) | Scope and safety layers for chat |
| [ADRs](./docs/adr/) | Lasting design decisions |
| [Product overview](./ai_knowledge_radar_project_overview.md) | Original vision & principles |
| [Research findings](./research/v1_research_findings.md) | Competitor and pipeline research |
| [Backend README](./backend/README.md) | Backend install / run / test |
| [Frontend README](./frontend/README.md) | Frontend install / run / test |

## AI gateway

Set AI_GATEWAY_BASE_URL to the HTTPS Langfuse OpenAI API root including /openai/v1 and AI_GATEWAY_API_KEY to a server-side gateway key before starting the API. Configure all five AI_*_MODEL values in .env.example to match gateway connections or virtual routes. The summary model must accept JSON object output. Generation uses Chat Completions with max_completion_tokens. Configure compatible providers and fallback policies in Langfuse. A Cursor agent key alone does not establish inference support. AI_GUARD_MODEL optionally selects a compatible attack classifier. Local safety rules remain active.

## CI

GitHub Actions (`.github/workflows/ci.yml`) runs backend `ruff` + `pytest` and frontend lint, tests and `tsc`/Vite build on every pull request. Tests need no secrets and no network.

## Design principles

- Signal over noise; finite ranked feed
- Grounded summaries (no invented facts)
- Raw source data separate from generated explanations
- SOLID boundaries: ports inward, adapters outward

## License

Proprietary / unlicensed for now — add a license before publishing.
