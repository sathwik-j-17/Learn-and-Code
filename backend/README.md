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

Set AI_GATEWAY_BASE_URL to the HTTPS Langfuse OpenAI API root including /openai/v1 and AI_GATEWAY_API_KEY to a server-side gateway key before starting the API. Configure all five AI_*_MODEL values in .env.example to match gateway connections or virtual routes. The summary model must accept JSON object output. Generation uses Chat Completions with max_completion_tokens. Configure compatible providers and fallback policies in Langfuse. A Cursor agent key alone does not establish inference support. AI_GUARD_MODEL optionally selects a compatible attack classifier. Local safety rules remain active.

### Sources

Live collectors include: `hf_daily_papers`, `hf_blog`, `openai_news`, `hacker_news`, `arxiv`, `github_search`, `deepmind_blog`, `google_research_blog`, `meta_engineering`, `hf_trending_models`, `hf_trending_datasets`, `hf_trending_spaces`. Pick a subset with `ENABLED_SOURCES=arxiv,hacker_news`.

Each source is isolated (a timeout or bad response only fails that source), items are deduped by content hash and canonical URL, arXiv is paced at 1 request / 3 s, and `HF_TOKEN` / `GITHUB_TOKEN` are only ever sent to their own hosts.

### Scheduler

`SCHEDULER_ENABLED=true` runs ingest every `INGEST_INTERVAL_MINUTES` (APScheduler, in-process, first run at startup unless `SCHEDULER_RUN_ON_STARTUP=false`). Runs never overlap; a manual trigger during a run gets `409`.

### Scripts

```bash
uv run python scripts/smoke_collectors.py               # live check of every collector
uv run python scripts/smoke_llm.py # billable gateway check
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

## Hybrid retrieval rollout

The default embedding provider is FastEmbed on CPU. From backend run `uv sync` and then `uv run python -m app.adapters.embeddings.local` once on each host with Qdrant enabled. This downloads the public quantized BAAI/bge-base-en-v1.5 weights into the ignored data/models directory. Persist that cache across restarts. Normal inference loads only cached files and never falls back to a hosted provider. The API still uses Langfuse for generation. The local index worker does not require a gateway key.

Use EMBEDDING_PROVIDER=fastembed, EMBEDDING_MODEL=BAAI/bge-base-en-v1.5, EMBEDDING_DIMENSIONS=768 and EMBEDDING_VERSION=v2. Use radar_items_v2 and radar_chunks_v2 for this generation. Do not reuse the old 1536-dimensional collections. Queries use the BGE retrieval instruction and a bounded process-local cache. Passage text and its title and section prefix share 510 WordPiece tokens, reserving two special tokens.

Set QDRANT_URL and QDRANT_API_KEY on the worker. Run `uv run python -m app.index_worker` to create missing collections and continuously process eligible Mongo records. Leave Qdrant settings empty for lexical search only. The optional langfuse embedding provider requires explicit selection, a compatible model, dimensions, new collection names and gateway credentials. It may incur charges.

Monitor raw_items.indexed_tag, indexed_revision, chunk_count, index_error and index_attempts. Missing tags and changed content trigger indexing. Leases expire after ten minutes. Failed jobs use capped exponential backoff. Chunk offsets refer to original Mongo text. The splitter uses bounded lexical tokens, heading and paragraph boundaries. It does not extract PDFs. Qdrant stores vectors and metadata. Temporary web items stay out of the index.

After checking coverage and sample results, point the API at the same collections with a read key. Search falls back to Mongo on outage. For model or chunker changes use fresh collection names and a new EMBEDDING_VERSION. Retain previous collections for rollback. Stale revisions are filtered during hydration. Physical removal of orphaned points and old generations needs a separate cleanup job. Never run two generations of workers concurrently against one set of indexing markers.

### Bounded local migration

Run `uv run python scripts/migrate_qdrant.py` for a read-only comparison of Mongo records with actual Qdrant point IDs. It loads the cached tokenizer and scans both collections, retaining point IDs in memory. Use this for a moderate corpus during a quiet window. The report counts complete records, missing records and obsolete points. It never deletes data.

Add `--apply 10` to index up to ten incomplete public items using local CPU inference. Run the read-only command again to verify. A retry repairs incomplete documents with deterministic IDs. Use separate collections for every embedding generation. The command refuses mixed generations and hosted inference. It leaves Mongo unchanged, so the continuous worker may re-embed those same documents once to set its own checkpoints.
