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

- Health: `GET http://localhost:8000/health` (LLM chain, sources, scheduler)
- OpenAPI: http://localhost:8000/docs
- Collect now: `POST /api/v1/pipeline/run` (header `X-Pipeline-Token` when `PIPELINE_TOKEN` is set)
- Auth: `POST /api/v1/auth/register|login|refresh|logout` (public). Product routes need the access cookie.
- Feed: `GET /api/v1/feed?section=news|hub` — raw items, no LLM; `401` without a session
- Item: `GET /api/v1/items/{id}` — raw item + cached summary (never generates)
- Summary on open: `POST /api/v1/items/{id}/summarize` — generates once, then cached
- Chat threads: `GET/POST/DELETE /api/v1/chat/threads` (`q`, `item_id`, cursor paging), `GET/PATCH/DELETE /api/v1/chat/threads/{id}`, `POST /api/v1/chat/threads/{id}/messages` with `{"content":"...","client_id":"..."}`. Legacy `POST /api/v1/chat` and `POST /api/v1/items/{id}/chat` still append the last user message.
- LLM usage/cost: `GET /api/v1/ops/usage` (same token)

`USE_MOCK_LLM=true` (default) avoids external LLM calls. For live summaries and chat:

```env
USE_MOCK_LLM=false
LLM_PROVIDER=hf_router          # google/gemma-3-4b-it via router.huggingface.co
LLM_FALLBACK_PROVIDER=groq      # openai/gpt-oss-20b
HF_TOKEN=hf_...
GROQ_API_KEY=gsk_...
```

Providers without a key are skipped; with no keys at all the mock is used.

### Sources

`COLLECTOR_MODE=live` (default) runs: `hf_daily_papers`, `hf_blog`, `openai_news`, `hacker_news`, `arxiv`, `github_search`, `deepmind_blog`, `google_research_blog`, `meta_engineering`, `hf_trending_models`, `hf_trending_datasets`, `hf_trending_spaces`. Pick a subset with `ENABLED_SOURCES=arxiv,hacker_news`. `COLLECTOR_MODE=stub` uses four offline sample items.

Each source is isolated (a timeout or bad response only fails that source), items are deduped by content hash and canonical URL, arXiv is paced at 1 request / 3 s, and `HF_TOKEN` / `GITHUB_TOKEN` are only ever sent to their own hosts.

### Scheduler

`SCHEDULER_ENABLED=true` runs ingest every `INGEST_INTERVAL_MINUTES` (APScheduler, in-process, first run at startup unless `SCHEDULER_RUN_ON_STARTUP=false`). Runs never overlap; a manual trigger during a run gets `409`.

### Scripts

```bash
uv run python scripts/smoke_collectors.py               # live check of every collector
uv run python scripts/smoke_llm.py --provider hf_router # live summary + chat (needs HF_TOKEN)
uv run python scripts/smoke_llm.py --provider groq      # needs GROQ_API_KEY
```

## Test

```bash
uv run pytest
uv run ruff check app tests
```

Tests use in-memory repositories, the mock LLM and saved source responses in `tests/fixtures/` (no Mongo, no network, no keys).

## Layout

```text
app/
  domain/        entities, enums, ports, hashing
  application/   ingest, list_feed, summarize, chat use cases
  adapters/      collectors, fetch, llm, persistence, ranking, ratelimit
  api/v1/        HTTP routes and schemas
  core/          settings, logging, container, database
```

## Extending collectors

Implement the `Collector` port (`async def collect() -> Sequence[CollectedItem]`) under `adapters/collectors/`, using the shared `HttpFetcher` and a pure `parse()` method. Add it to `LIVE_SOURCES` and the factory in `adapters/collectors/__init__.py`, save a real response under `tests/fixtures/`, and test `parse()` against it. Put popularity numbers in `metrics` (they feed the ranker) and keep `extracted_content` extractive.
