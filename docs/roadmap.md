# Product roadmap (engineering edition)

This document is the **source of truth for planned versions**. Product vision remains in [ai_knowledge_radar_project_overview.md](../ai_knowledge_radar_project_overview.md). Detailed requirements live under [features/](./features/README.md).

## North star (unchanged)

> Know what is happening in AI, understand why it matters, and go deeper only when you want to.

Signal over noise. Clarity over jargon. Useful context over raw links.

## Version map

| Version | Theme | Status | Primary outcomes |
|---|---|---|---|
| **V1** | Discovery core | In progress (live sources) | Collect → ranked raw feed → explain on open (cached) → chat with the post |
| **V2** | Accounts & personalization | Planned | AuthN/AuthZ, profiles, topic prefs, bookmarks, personalized ranking |
| **V3** | Minimal app | Planned | Installable mobile-first experience (PWA first), push for high-value items |
| **V4** | Extended intake & social | Planned | Instagram reel URL ingest; user-shared posts; moderation |
| **V5** | Research & conversational AI | Planned | Paper sources; chatbot; “ask about paper/concept” RAG |
| **V6** | Trends & companion | Planned | Trend intelligence; personalized briefings; multi-channel digests |
| **V7** | Scale & platform | Planned | Queues, caching, multi-instance, SLOs, cost/abuse controls |

### How this maps to the original overview

| Original overview label | Where it lives now |
|---|---|
| V1 MVP | **V1** |
| V2 Personalization | **V2** |
| V3 Research / broader sources | **V5** (papers + research depth) |
| V4 Trend intelligence | **V6** |
| V5 Personal AI knowledge companion | **V6** (+ chat foundations in **V5**) |
| New: Instagram reels | **V4** (paste) → **V6** (branded IG inbox / “shared from reel”) |
| New: Minimal app | **V3** |
| New: Auth / user-specific | **V2** |
| New: User posts | **V4** |
| New: Chatbot / ask paper | **V5** |
| New: Scaling | **V7** (and incremental hardening each version) |

## Dependency graph (do not reorder lightly)

```text
V1 Discovery core
  └─► V2 Auth + personalization
        ├─► V3 Minimal app (needs identity for sync/push)
        ├─► V4 Social + Instagram paste (needs identity + moderation roles)
        └─► V5 Chat / ask-paper (needs user context + saved knowledge)
              └─► V6 Trends + companion + IG inbound account
                    └─► V7 Hard scale (can start earlier for infra spikes)
```

**Rule:** V7 scaling work may be pulled forward as spikes when load or cost forces it, but product features should still land in V2–V6 order unless an ADR says otherwise.

## V1 — Discovery core

**Goal:** Validate that the app can consistently discover worthwhile AI developments and explain them clearly.

### Already present

- Layered FastAPI backend (domain → application → adapters → api)
- Live collectors: HF Daily Papers, HF blog, HF trending models/datasets/Spaces, arXiv, Hacker News (Algolia), GitHub Search, OpenAI News, Google DeepMind, Google Research, Meta Engineering (stubs kept for offline dev)
- Raw feed with no LLM at ingest; transparent ranking (freshness + source tier + engagement + AI relevance) with a per-source cap ([ADR 0002](./adr/0002-raw-feed-lazy-summaries.md))
- Summary generated on first open and cached (HF router `google/gemma-3-4b-it`, Groq `openai/gpt-oss-20b` fallback, mock without keys)
- “Chat with this post”, grounded in the item text, rate-limited per client
- APScheduler ingest, protected pipeline trigger, LLM cost logging, GitHub Actions CI
- Tests: collectors against saved fixtures, ingest, ranking, summary cache, chat, rate limits, ops

### Remaining before V1 “done”

- Anthropic newsroom HTML adapter (no RSS)
- Title-similarity merge / corroboration across sources
- Summary quality checks on real model output (grounding, uncertainty fields)
- Shared rate limits / usage store (Redis) before running more than one API replica
- Deployment (hosted Mongo, secrets, a single scheduler instance)

**Exit criteria:** A user can open the feed for a few minutes and leave knowing what is new, why it matters, and whether to go deeper — using **live** sources, not only stubs.

Spec: [features/v1-discovery-core.md](./features/v1-discovery-core.md)

---

## V2 — Accounts, auth, personalization

**Goal:** Make the product multi-user and preference-aware without breaking the finite feed principle.

### Features

1. **Authentication** — register / login / logout / session or JWT refresh
2. **Authorization** — roles (`user`, `moderator`, `admin`); resource ownership
3. **User profile** — display name, topics of interest, timezone, digest prefs
4. **Personalized ranking** — topic weights + engagement signals
5. **Bookmarks / read-later / read state**
6. **Thumbs up/down** (optional) feeding ranker

**Prerequisites:** V1 live collectors stable enough that personalization has content worth filtering.

Spec: [features/v2-accounts-personalization.md](./features/v2-accounts-personalization.md)

---

## V3 — Minimal app

**Goal:** A lightweight daily habit surface — open, scan, deep-dive, leave.

### Features

1. **PWA** (primary): installable, offline shell, feed cache
2. Optional later: React Native / Expo thin client sharing the same API
3. Mobile-first feed/detail UX polish
4. **Push notifications** for high-value discoveries (opt-in)
5. Share sheet → open discovery / paste reel URL (hooks into V4)

**Prerequisites:** V2 auth (for sync across devices and push tokens).

Spec: [features/v3-minimal-app.md](./features/v3-minimal-app.md)

---

## V4 — Extended intake & social

**Goal:** Let the feed grow from more than scheduled collectors — user and social intake — without becoming spam.

### Features

1. **Instagram reel link paste** — user pastes a reel URL → extract metadata/transcript/caption → grounded summary → discovery card tagged `source_type=instagram_reel`
2. **User-generated posts** — share AI news with title, URL, optional commentary; pipeline explains or attaches to existing discovery
3. **Moderation queue** — report, hide, approve for public feed
4. **Attribution UI** — “Shared by @user” / “From Instagram reel”
5. **Phase B (later in V4 or V6):** branded newsletter Instagram account; inbound shares create feed items marked **Shared from reel**

**Prerequisites:** V2 identity + roles. Legal review of Instagram scraping/API constraints before Phase B.

Spec: [features/v4-instagram-and-ugc.md](./features/v4-instagram-and-ugc.md)

---

## V5 — Research depth & conversational AI

**Goal:** Go beyond headlines into papers and interactive Q&A over the knowledge base.

### Features

1. **Research sources** — arXiv categories, HF Daily Papers, Papers with Code (as available)
2. **Paper-aware explanations** — practical implications, not abstract-only paraphrase
3. **In-app chatbot** — ask across discoveries the user can access
4. **Ask about a specific paper or concept** — paste arXiv ID / title / concept name → grounded answer with citations to stored discoveries/raw extracts
5. Embeddings + retrieval index over discoveries (and optional paper chunks)

**Prerequisites:** V2 user context; V1/V4 content volume high enough for RAG to be useful.

Spec: [features/v5-research-and-chat.md](./features/v5-research-and-chat.md)

---

## V6 — Trends, companion, distribution

**Goal:** Move from “items” to “patterns,” and from “open the app” to “the product finds you.”

### Features

1. **Trend intelligence** — topic momentum, clusters, related timelines
2. **Personal companion** — daily/weekly briefing; follow topics/projects/researchers
3. **Learning paths** — beginner → advanced chains across discoveries
4. **Delivery channels** — email digest; optional WhatsApp; push already from V3
5. **Instagram brand account inbound** (if not finished in V4) — DM/share-to-account → customized feed entries

Spec: [features/v6-trends-and-companion.md](./features/v6-trends-and-companion.md)

---

## V7 — Scale & platform hardening

**Goal:** Keep signal quality while traffic, content volume, and LLM cost grow.

### Features

1. Async workers / job queue for collect + explain
2. Caching (feed, discovery detail, LLM results)
3. Horizontal API instances; sticky-free design
4. Rate limits, abuse prevention, cost budgets per user/org
5. Observability: metrics, traces, pipeline dashboards
6. Backup/restore, migration playbooks, SLOs

Spec: [features/v7-scaling-platform.md](./features/v7-scaling-platform.md)

---

## Cross-cutting work (every version)

Track these in PRs even when not a “feature”:

- Docs + ADRs for material decisions
- Tests (unit for domain; API for contracts; evals for LLM outputs where feasible)
- Security review for any user content or new external fetch
- Cost estimate for LLM/token usage
- Feature flags for risky launches

## Suggested contribution entry points

| If you want to work on… | Start with |
|---|---|
| Real source collectors | V1 spec + `backend/app/adapters/collectors/` |
| Auth / JWT / users | V2 spec |
| Mobile / PWA | V3 spec + `frontend/` |
| Instagram / UGC | V4 spec |
| Chat / RAG / papers | V5 spec |
| Trends / digests | V6 spec |
| Workers / Redis / K8s | V7 spec |

## Change control

1. Propose roadmap changes via PR to this file + the affected feature spec.
2. If a decision changes stack or data model permanently, add an ADR under `docs/adr/`.
3. Do not mark a version “done” without meeting its exit criteria in the feature spec.
