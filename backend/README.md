# Backend — AI Knowledge Radar

FastAPI service with clean architecture: domain ports, application use cases, and adapters for collectors, LLM, ranking, and MongoDB.

## Setup

```bash
cd backend
uv sync --extra dev
```

Copy env from repo root:

```bash
cp ../.env.example ../.env
```

Start MongoDB (from repo root):

```bash
docker compose up -d
```

## Run

```bash
uv run uvicorn app.main:app --reload --app-dir .
```

- Health: `GET http://localhost:8000/health`
- OpenAPI: http://localhost:8000/docs
- Seed stubs: `POST http://localhost:8000/api/v1/pipeline/run`
- Feed: `GET http://localhost:8000/api/v1/feed`

`USE_MOCK_LLM=true` avoids external LLM calls. For live explanations set:

```env
USE_MOCK_LLM=false
LLM_PROVIDER=openai_compatible
LLM_API_KEY=gsk_...
LLM_BASE_URL=https://api.groq.com/openai/v1
LLM_MODEL=openai/gpt-oss-120b
```

## Test

```bash
uv run pytest
uv run ruff check app tests
```

API and ingest tests use in-memory repositories (no Mongo required).

## Layout

```text
app/
  domain/        entities, enums, ports, hashing
  application/   ingest, list_feed use cases
  adapters/      collectors, llm, persistence, ranking
  api/v1/        HTTP routes and schemas
  core/          settings, logging, container, database
```

## Extending collectors

Implement the `Collector` port (`async def collect() -> Sequence[CollectedItem]`) under `adapters/collectors/`, then register in `build_stub_collectors()` (or a future factory that mixes stub/live adapters).
