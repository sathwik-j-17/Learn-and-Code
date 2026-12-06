# Architecture

## Purpose

AI Knowledge Radar discovers Generative AI developments, compresses them into grounded explanations, and presents a finite ranked discovery feed with progressive depth (30s summary → explanation → deep dive → original source).

## Layered design

Dependency rule: **outer layers depend inward**. Domain has no FastAPI/Mongo/HTTP imports.

| Layer | Path | Responsibility |
|---|---|---|
| API | `backend/app/api` | HTTP transport, request/response schemas |
| Application | `backend/app/application` | Use cases: ingest, explain, list feed |
| Domain | `backend/app/domain` | Entities, value objects, ports (interfaces) |
| Adapters | `backend/app/adapters` | Collectors, LLM clients, Mongo repos, ranker |
| Core | `backend/app/core` | Settings, logging, app lifespan |

## Data flow

```text
Scheduled / manual pipeline run
        |
        v
  Source collectors (ports → adapters)
        |
        v
  Normalize + content-hash dedupe
        |
        v
  LLM explanation (structured JSON)
        |
        v
  Persist RawItem + Discovery
        |
        v
  Rank (recency + source tier + relevance)
        |
        v
  FastAPI feed  →  React discovery UI
```

## Core entities

### RawItem

Original collected material, kept separate from generated text so summaries can be regenerated and audited.

- source name / type
- title, URL
- extracted content
- publication + collection timestamps
- content hash
- processing status

### Discovery

Generated explanation linked to a raw item.

- 30-second summary, problem, how it works, why it matters, who should care
- category, deep dive
- relevance score, composite rank score
- model + prompt version

## Ports (interfaces)

- `Collector` — fetch candidate items from one source
- `LlmClient` — produce structured explanations from source text
- `RawItemRepository` / `DiscoveryRepository` — persistence
- `Ranker` — score discoveries for the feed

## LLM adapters

| Adapter | Env | Notes |
|---|---|---|
| `MockLlmClient` | `USE_MOCK_LLM=true` / `LLM_PROVIDER=mock` | Deterministic fixture explanations |
| `OpenAICompatibleLlmClient` | `LLM_PROVIDER=openai_compatible` | Groq / OpenAI / OpenRouter-compatible `/chat/completions` |

## Frontend

Vite + React + TypeScript. Talks only to the public REST API (`/api/v1/*`). Cards show scannable summaries; detail view exposes progressive depth.

## Related docs

- [Docs index](./README.md)
- [Roadmap](./roadmap.md)
- [Feature specs](./features/README.md)
- [Code map](./engineering/code-map.md)
- [Dependencies](./dependencies.md)
- [Contributing](./contributing.md)
- [Product overview](../ai_knowledge_radar_project_overview.md)
- [Research findings](../research/v1_research_findings.md)
- [NFRs](./nfrs.md)
- [ADR 0001 — stack choices](./adr/0001-stack-choices.md)
