# ADR 0001 — Stack choices for V1

## Status

Accepted — 2026-12-06

## Context

We need a small, documented monorepo that can evolve from stub collectors to real ingestion without rewriting the core. Product overview and research pointed at FastAPI + React + MongoDB with a clean layered backend.

## Decision

| Concern | Choice | Why |
|---|---|---|
| Backend | Python 3.12-compatible FastAPI (async) | Fits collectors + LLM I/O; strong typing with Pydantic |
| Persistence | MongoDB + Motor + Beanie | Matches product overview; flexible documents for raw vs generated content |
| Frontend | React + Vite + TypeScript | Overview specifies React; Vite keeps V1 lighter than Next.js |
| Python tooling | uv + Ruff + pytest | Fast installs, linting, testability |
| LLM | OpenAI-compatible client + mock default | Swap providers without changing use cases |
| Scheduling | Manual `POST /pipeline/run` first; APScheduler later | Validate pipeline before background jobs |

## Consequences

- Semantic dedupe (pgvector) would require Postgres later or an external vector store; deferred until URL/title dedupe is insufficient.
- Next.js features (SSR, App Router) are not available; acceptable for an authenticated-later SPA feed.
- Docker Compose provides Mongo locally; developers without Docker can point `MONGODB_URI` at any reachable instance, while unit tests use fakes.
