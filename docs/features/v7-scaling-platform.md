# V7 — Scaling & platform hardening

**Status:** `planned` (spikes allowed earlier when load/cost demands)  
**Depends on:** meaningful traffic or pipeline volume; can borrow pieces into V2–V6

## 1. Problem & goals

As collectors, LLM calls, chat RAG, and users grow, the V1 in-process design will hit limits:

- Request threads blocked by long explain jobs
- Mongo / API single instance bottlenecks
- Unbounded LLM spend
- Weak abuse controls on UGC/chat

V7 makes the platform operable at larger scale without changing product principles.

## 2. User / operator stories

- As an operator, I run multiple API replicas behind a load balancer with no sticky sessions.
- As an operator, collect/explain jobs run on workers and can retry independently.
- As an operator, I see dashboards for pipeline success, queue lag, LLM cost, error rate.
- As a user, the feed stays fast even when the pipeline is busy.
- As security, abusive clients are rate-limited before they drain the LLM budget.

## 3. Functional requirements

### 3.1 Async execution

| Job | Queue | Notes |
|---|---|---|
| Source collect | `collect` | Per-source tasks |
| Explain | `explain` | Backpressure when LLM saturated |
| Reel extract | `intake` | V4 |
| Embed/index | `index` | V5 |
| Trends/briefings/digests | `batch` | V6 |
| Push/email | `notify` | V3/V6 |

API accepts work → enqueues → returns job id when needed. Feed reads stay on DB/cache only.

### 3.2 Caching

- Cache ranked global feed fragments (short TTL)
- Cache discovery detail by id
- Cache LLM outputs by `(content_hash, prompt_version, model)`
- Chat: cache frequent concept answers carefully (invalidate on index update)

### 3.3 Horizontal scale

- Stateless API containers
- Externalize Mongo, queue, cache, object storage
- Rolling deploys; health + readiness probes
- No local disk dependency for request handling

### 3.4 Cost & abuse controls

- Per-user daily LLM token budget
- Per-IP / per-user rate limits on auth, intake, chat
- Circuit breaker when provider errors spike
- Kill switch feature flags for expensive paths

### 3.5 Observability & SLOs

Metrics (minimum):

- Pipeline: collected, explained, failed, duplicates, lag
- API: latency p50/p95, 5xx rate
- LLM: tokens, cost estimate, error rate
- Queue: depth, age of oldest job

Suggested SLOs (tune later):

- Feed p95 < 300ms (cached) / < 800ms (uncached)
- Explain job success > 95% over 24h
- Chat p95 time-to-first-token < 3s

### 3.6 Data ops

- Backup/restore runbooks for Mongo
- Migration guidelines for document schema changes
- Retention: raw extracts vs discoveries vs chat logs

## 4. Proposed architecture (target)

```text
           ┌────────────┐
Clients ─► │ API replicas│ ─► Cache (Redis)
           └─────┬──────┘
                 │ enqueue
           ┌─────▼──────┐
           │ Job queue  │  (Redis/SQS/Rabbit)
           └─────┬──────┘
        ┌────────┼────────┐
        ▼        ▼        ▼
     Workers  Workers  Workers
        │        │        │
        └────────┼────────┘
                 ▼
              MongoDB (+ vector store)
                 │
                 ▼
            LLM provider (Groq/…)
```

## 5. Dependencies

| Dependency | Purpose |
|---|---|
| Redis (or cloud equivalent) | Cache + optional queue |
| SQS / RabbitMQ / Celery / ARQ / Dramatiq | Job queue |
| Prometheus + Grafana or vendor APM | Metrics |
| OpenTelemetry | Traces |
| Object storage (S3) | Media/thumbnails |
| Container hosting (Fly/Render/AWS/GCP) | Compute |

See [dependencies.md](../dependencies.md).

## 6. Implementation notes

- Introduce `JobEnqueuer` port early so V4/V5 can call it without rewrite
- Keep use cases sync-compatible for tests with in-memory queue
- ADR required before adopting a queue technology
- Do not put LLM calls on the request path for intake once workers exist

## 7. Test plan

- Load test feed read path
- Worker retry/idempotency tests (same job twice → one discovery)
- Chaos: LLM 429 → backoff, no poison queue
- Budget enforcement unit tests

## 8. Exit criteria

- [ ] API runs ≥2 instances against shared Mongo
- [ ] Collect/explain off request path
- [ ] Dashboards for pipeline + LLM cost live
- [ ] Rate limits documented and enforced on expensive endpoints
- [ ] Backup restore drill completed once
- [ ] Runbooks in `docs/runbooks/` (create when implementing)

## 9. Out of scope

- Multi-region active-active (unless demanded)
- Building our own LLM infra
- Kubernetes complexity before a simpler container platform fails

## 10. Open questions

- Redis+ARQ vs cloud SQS+workers?
- Stay on Mongo when adding vectors, or introduce Postgres/pgvector?
