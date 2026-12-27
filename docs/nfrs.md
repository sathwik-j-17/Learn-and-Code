# Non-Functional Requirements (V1 skeleton)

## Reliability

- Collectors and LLM calls fail independently; one source failure must not abort the whole pipeline.
- Pipeline run returns per-source results and counts.
- Deduplicate by content hash / canonical URL before explaining.

## Observability

- Structured application logging with configurable `LOG_LEVEL`.
- Health endpoint (`GET /health`) for liveness checks.
- Prompt and model version stored on each Discovery for auditability.

## Security

- Secrets only via environment variables (see `.env.example`).
- Never commit `.env`.
- Treat all collected HTML/text as untrusted input.
- Future: SSRF guards on page fetches (not required while collectors are stubs).
- V2 Layer-1: Argon2id password hashes; JWT access + rotating refresh in HttpOnly cookies; auth endpoints rate-limited; production refuses the public JWT default and uses Secure cookies; never return password hashes or raw tokens in JSON.

## Cost control

- `USE_MOCK_LLM=true` by default for local development.
- Skip re-explanation of items already processed with the same content hash.
- Prefer short grounded extracts over full-page dumps in prompts.

## Performance

- Feed endpoint returns a finite ranked list (default limit, not unbounded scroll).
- Ranking is a transparent composite score (no opaque ML recommender in V1).

## Testability

- Domain and use cases depend on ports; adapters are swappable.
- Unit tests use in-memory/fake repositories (no live Mongo required for CI).
- Stub collectors provide deterministic fixtures.

## Maintainability

- SOLID boundaries: ports in domain/application, implementations in adapters.
- One responsibility per module; thin API layer.
- Docs updated with structural changes (README, architecture, ADRs).

## Accessibility / UX quality bar

- Feed cards readable without opening a deep dive.
- Original source links always available.
- Summaries must not invent facts not present in source extract.
