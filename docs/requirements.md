# Initial requirements baseline

This is the **shared requirements backlog** for alignment. Version-specific detail lives in [features/](./features/README.md). NFRs that apply globally also appear in [nfrs.md](./nfrs.md).

**Legend:** `MVP` = required for V1 acceptance · `V2+` = later · `END` = end-state vision

---

## 1. Product requirements

| ID | Requirement | Priority |
|---|---|---|
| PR-01 | Product acts as personal AI research/tech analyst for Generative AI | MVP |
| PR-02 | Primary UX is a finite ranked discovery feed with progressive depth | MVP |
| PR-03 | Summaries are grounded in source extracts; uncertainty is explicit | MVP |
| PR-04 | Always provide path to original source | MVP |
| PR-05 | Signal over noise: prefer fewer high-value items over volume | MVP |
| PR-06 | Multi-user accounts with preferences and bookmarks | V2 |
| PR-07 | Installable minimal mobile experience with sparse push | V3 |
| PR-08 | Users can submit Instagram/AI video links for summarization | V4 |
| PR-09 | Users can share news posts into a moderated community intake | V4 |
| PR-10 | Brand IG inbound creates “Shared from reel” feed items | V4/V6 |
| PR-11 | Research paper sources with practical explanations | V5 |
| PR-12 | Chatbot over knowledge base with citations | V5 |
| PR-13 | Ask about a specific paper or concept | V5 |
| PR-14 | Trend views and personalized briefings/digests | V6 |
| PR-15 | Platform scales via workers, cache, multi-instance, budgets | V7 |

---

## 2. Functional requirements — MVP (V1)

### 2.1 Collection

| ID | Requirement |
|---|---|
| FR-C1 | Collect from GitHub Trending (AI-relevant), OpenAI blog, Anthropic news, Hacker News |
| FR-C2 | Normalize into a common item shape (title, url, source, timestamps, extract) |
| FR-C3 | Dedupe by canonical URL / content hash |
| FR-C4 | Isolate per-source failures; report counts/errors per run |
| FR-C5 | Support scheduled and/or manual pipeline execution |

### 2.2 Explanation

| ID | Requirement |
|---|---|
| FR-E1 | Generate structured fields: 30s summary, problem, how it works, why it matters, who should care, category, deep dive |
| FR-E2 | Persist model id + prompt version |
| FR-E3 | Do not invent benchmarks/dates/claims absent from extract |
| FR-E4 | Support mock LLM for offline/dev and OpenAI-compatible live provider |

### 2.3 Feed & UI

| ID | Requirement |
|---|---|
| FR-F1 | Ranked feed API with limit |
| FR-F2 | Discovery detail by id |
| FR-F3 | Web UI cards show title, source, category, 30s summary, why it matters |
| FR-F4 | Detail view shows progressive sections + source link |
| FR-F5 | Transparent ranking using recency + source tier + relevance (minimum) |

### 2.4 Data

| ID | Requirement |
|---|---|
| FR-D1 | Store raw items separately from generated discoveries |
| FR-D2 | Allow regeneration of summaries from raw extracts later |

---

## 3. Functional requirements — post-MVP (summary)

| Area | Key requirements | Version |
|---|---|---|
| AuthN | Register, login, logout, refresh, password hashing | V2 |
| AuthZ | Roles user/moderator/admin; ownership checks | V2 |
| Personalization | Topic prefs, bookmarks, read state, boosted ranking | V2 |
| Minimal app | PWA, offline shell, push opt-in | V3 |
| Reel paste | URL allowlist, extract job, explain, attribution | V4 |
| UGC posts | Create/report/moderate; public gate on approval | V4 |
| Research | arXiv/HF collectors; practical paper briefs | V5 |
| Chat / ask | Threads, RAG, citations, paper/concept modes | V5 |
| Trends | Topic momentum, timelines | V6 |
| Companion | Follows, briefings, digests | V6 |
| Scale | Queues, cache, replicas, rate limits, observability | V7 |

Full acceptance criteria: per-feature specs.

---

## 4. Non-functional requirements (initial + scaling)

### 4.1 Apply from day one (MVP+)

| ID | Category | Requirement |
|---|---|---|
| NFR-01 | Reliability | One failing source must not fail entire pipeline |
| NFR-02 | Quality | Grounded generation; uncertainty when needed |
| NFR-03 | Security | Secrets in env; no secrets in git |
| NFR-04 | Security | Treat scraped/user text as untrusted |
| NFR-05 | Testability | Domain/use cases testable with fakes; CI green |
| NFR-06 | Maintainability | Clean architecture / SOLID ports-adapters |
| NFR-07 | Cost | Mock path for tests; cache explains by content hash when possible |
| NFR-08 | UX | Finite feed; scannable cards; mobile-friendly layout |

### 4.2 Strengthen as we grow (V2–V7)

| ID | Category | Requirement | From |
|---|---|---|---|
| NFR-10 | Security | Auth rate limits; SSRF guards on URL fetch | V2/V4 |
| NFR-11 | Security | Moderation + abuse controls for UGC/chat | V4/V5 |
| NFR-12 | Privacy | Account data retention; Meta deletion callbacks if IG | V2/V4 |
| NFR-13 | Performance | Feed p95 targets; cache hot paths | V7 (earlier if needed) |
| NFR-14 | Scalability | Stateless API; async workers for collect/explain | V7 |
| NFR-15 | Observability | Metrics for pipeline, LLM cost, queue lag, API errors | V7 |
| NFR-16 | Operability | Backups, runbooks, feature flags | V7 |
| NFR-17 | Cost | Per-user LLM budgets on chat/intake | V5/V7 |

Scaling design detail: [features/v7-scaling-platform.md](./features/v7-scaling-platform.md).

---

## 5. Data requirements (conceptual)

| Entity | MVP | Later |
|---|---|---|
| RawItem | Yes | + media metadata, submitter |
| Discovery | Yes | + attribution, moderation, intake channel |
| User | No | V2 |
| UserDiscoveryState | No | V2 |
| IntakeJob | No | V4 |
| EmbeddingChunk | No | V5 |
| ChatThread/Message | No | V5 |
| Topic / Briefing | No | V6 |
| Job / Queue state | Manual pipeline OK | V7 workers |

---

## 6. Interface requirements

| Interface | MVP | Later |
|---|---|---|
| REST JSON API | Yes | Versioned `/api/v1` remains |
| Web React UI | Yes | Auth, chat, trends pages |
| PWA | No | V3 |
| Email / WhatsApp | No | V6 |
| Instagram Graph webhooks | No | V4 Phase B |

---

## 7. Compliance / legal requirements (planning)

| ID | Requirement | When |
|---|---|---|
| LR-01 | Respect source ToS / robots where applicable | MVP collectors |
| LR-02 | Do not present generated text as the original source | MVP |
| LR-03 | Privacy policy for accounts | V2 |
| LR-04 | UGC terms + moderation policy | V4 |
| LR-05 | Meta platform policies if IG product features ship | V4B |

---

## 8. Traceability

| This doc | Deeper detail |
|---|---|
| MVP FRs | [features/v1-discovery-core.md](./features/v1-discovery-core.md) |
| Auth / personalization | [features/v2-accounts-personalization.md](./features/v2-accounts-personalization.md) |
| App | [features/v3-minimal-app.md](./features/v3-minimal-app.md) |
| Instagram / UGC | [features/v4-instagram-and-ugc.md](./features/v4-instagram-and-ugc.md) |
| Chat / papers | [features/v5-research-and-chat.md](./features/v5-research-and-chat.md) |
| Trends / digests | [features/v6-trends-and-companion.md](./features/v6-trends-and-companion.md) |
| Scale | [features/v7-scaling-platform.md](./features/v7-scaling-platform.md) |
| SOW / MVP gate | [sow-mvp.md](./sow-mvp.md) |
| End state | [vision-end-state.md](./vision-end-state.md) |
