# Contributing guide

Thanks for helping build AI Knowledge Radar. This guide is for engineers shipping code against the versioned roadmap.

## 1. Before you write code

1. Read [docs/README.md](./README.md) reading order — especially end goal, SOW/MVP, requirements, and app flows.
2. Pick a version/feature from [roadmap.md](./roadmap.md).
3. Open the matching spec under [features/](./features/README.md).
4. If your change alters stack or data contracts, plan an ADR in `docs/adr/`.

## 2. Dev setup

Follow the root [README](../README.md) quick start.

Minimum checks before a PR:

```bash
# backend
cd backend
uv sync --extra dev
uv run pytest
uv run ruff check app tests

# frontend
cd ../frontend
npm test
npm run build
```

## 3. Architecture rules (non-negotiable)

- **Dependency rule:** `api` → `application` → `domain` ← `adapters`
- Domain must not import FastAPI, Motor/Beanie, httpx, or React
- New external systems = new **port** in domain/application + adapter implementation
- Prefer extending use cases over putting logic in routers
- Keep raw source data separate from generated explanations

## 4. How to propose a feature

1. Ensure it maps to a roadmap version (or propose a roadmap PR).
2. Update / add a feature spec section (requirements, API, data model, tests).
3. Implement behind a feature flag when risky (`SETTINGS` / env).
4. Include tests + docs in the same PR when behavior changes.

### PR checklist

- [ ] Spec reference linked in PR description (`docs/features/vN-...`)
- [ ] Tests added/updated
- [ ] Docs updated (README / architecture / feature spec)
- [ ] No secrets committed (`.env` gitignored)
- [ ] LLM costs considered (mock path still works)
- [ ] For user content / scraping: security + ToS notes in spec

## 5. Coding standards

### Backend

- Python 3.10+; type hints on public functions
- Ruff for lint
- pytest-asyncio for async tests
- Use in-memory fakes for unit/API tests unless integration is explicitly required

### Frontend

- TypeScript strictness as configured
- Keep feed scannable; avoid dashboard clutter in primary UX
- Prefer accessible buttons/links; progressive detail pattern

### Commits

- Prefer small PRs scoped to one feature slice
- Message focuses on why (e.g. “add HN Algolia collector for V1 live intake”)

## 6. LLM / grounding rules

- Pass source extracts into prompts; forbid invented benchmarks/dates
- Persist `model` + `prompt_version` on discoveries
- Add/adjust evals when changing prompt schemas
- Default local/dev should still run with `USE_MOCK_LLM=true`

## 7. Security baseline for contributors

- Never commit API keys; use `.env`
- Treat all fetched HTML/user text as untrusted
- New fetchers need SSRF guards before production (block link-local/metadata IPs)
- UGC features need authz + moderation hooks from day one (see V4)

## 8. Suggested first contributions

| Experience level | Good first tasks |
|---|---|
| New to repo | V1 live RSS collector + tests; frontend empty states |
| Intermediate | V2 auth register/login; bookmark API |
| Advanced | V4 reel intake port; V5 RAG; V7 job queue |

## 9. Communication

- Questions about product priority → update/discuss roadmap
- Questions about “how do we do X in code?” → architecture + code map
- Disagreements on stack → ADR with alternatives considered
