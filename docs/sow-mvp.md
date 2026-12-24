# Statement of Work (SOW) & MVP definition

**Document type:** Alignment / contracting-style scope for the team  
**Audience:** Engineers, product, collaborators  
**Related:** [vision-end-state.md](./vision-end-state.md) · [roadmap.md](./roadmap.md) · [requirements.md](./requirements.md)

---

## 1. Project name

**AI Knowledge Radar** (working title; repo: `Learn-and-Code`)

## 2. Problem statement

Generative AI evolves across papers, repos, lab blogs, communities, and short video. Individuals cannot monitor all sources. Even when they find items, content is too long, too jargon-heavy, or lacks practical context.

## 3. Objective

Build a product that:

1. **Discovers** relevant Generative AI developments from selected sources  
2. **Compresses** them into grounded, plain-language structured explanations  
3. **Enables exploration** from 30-second skim → deep dive → original source  

Primary interface: a **finite ranked discovery feed** (app/web), not an email-first dump of links.

## 4. Scope of work (phases)

This SOW covers delivery through the roadmap. **MVP = V1 complete** (not the full end state).

| Phase | Scope | Deliverable |
|---|---|---|
| **MVP (V1)** | Discovery core | Live collectors + explain + ranked feed + progressive UI |
| **V2** | Accounts & personalization | AuthN/AuthZ, prefs, bookmarks, personalized ranking |
| **V3** | Minimal app | PWA install + mobile UX + opt-in push |
| **V4** | Intake & social | Reel paste, user posts, moderation; IG inbound Phase B |
| **V5** | Research & chat | Papers, chatbot, ask paper/concept |
| **V6** | Trends & companion | Trends, briefings, digests |
| **V7** | Scale | Workers, cache, multi-instance, SLOs, cost controls |

Detailed requirements: [features/](./features/README.md).

## 5. MVP definition (V1) — in / out

### 5.1 In scope (MVP must ship)

| Area | Requirement |
|---|---|
| Sources | GitHub Trending (AI-filtered), OpenAI blog, Anthropic news, Hacker News (Algolia + AI relevance) |
| Pipeline | Collect → extract → dedupe → LLM structured explain → store → rank |
| Data | Separate `RawItem` and `Discovery`; content hash; prompt/model version |
| API | Health, feed, discovery detail, pipeline run (or scheduled equivalent) |
| UI | Web feed + progressive detail + source link |
| Quality | Grounded summaries; uncertainty when extract lacks detail |
| Eng | Layered backend, tests for ranking/ingest/API, runnable docs |

### 5.2 Explicitly out of MVP

- Authentication / multi-user personalization  
- Instagram / UGC posts  
- Chatbot / RAG / arXiv at scale  
- Native mobile store apps  
- WhatsApp / email digests  
- Trend analytics  
- Multi-region / full worker platform (basic scheduler OK)  
- Social comments, voting, public follower graphs  

### 5.3 MVP success criteria

> A user spends a few minutes in the app and leaves understanding the AI developments that are actually worth knowing about — from **live** sources.

Operational:

- [ ] Four sources produce real items when they publish  
- [ ] Duplicates collapsed by URL/hash  
- [ ] Feed is finite and ranked  
- [ ] Spot-check summaries do not invent unsupported claims  
- [ ] Automated tests pass; quick start documented  

## 6. Roles & responsibilities (suggested)

| Role | Responsibility |
|---|---|
| Product / owner | Prioritize versions; protect signal-over-noise principle |
| Backend engineers | Collectors, pipeline, API, data, LLM adapters |
| Frontend engineers | Feed/detail UX, later auth/app/chat UI |
| (Later) Mobile | PWA / native shell |
| (Later) Ops | Workers, monitoring, cost budgets |

Anyone can contribute across layers if they follow [contributing.md](./contributing.md).

## 7. Assumptions

- LLM access via OpenAI-compatible API (e.g. Groq) with controllable cost  
- MongoDB acceptable for V1 documents; vector DB decision deferred to V5 ADR  
- Instagram arbitrary-reel scraping may be legally/technically constrained — Phase A uses compliant/best-effort extraction + user caption fallback  
- Team will not treat “more sources” as progress until V1 quality holds  

## 8. Constraints

- Grounding > flashy copy  
- Prefer small source set done well  
- Secrets never committed  
- Clean architecture: ports/adapters; no framework leakage into domain  

## 9. Deliverables checklist (MVP)

| Deliverable | Location / form |
|---|---|
| Working monorepo | `backend/`, `frontend/` |
| Env template | `.env.example` |
| Architecture + NFR docs | `docs/` |
| Feature/roadmap docs | `docs/roadmap.md`, `docs/features/` |
| Live V1 collectors | adapters replacing stubs |
| Scheduler or documented cron | pipeline automation |
| Test suite | pytest + frontend vitest |

## 10. Timeline guidance (relative, not calendar dates)

Use roadmap order; do not parallelize V4 social before V2 auth without an ADR.

Suggested sequencing:

1. Finish V1 live collectors + scheduler  
2. V2 auth (unblocks almost everything user-specific)  
3. V3 minimal app in parallel with early V4 paste spike if staffed  
4. V5 only after enough content exists to retrieve  

## 11. Change control

- Scope changes to MVP require updating this file + [features/v1-discovery-core.md](./features/v1-discovery-core.md)  
- Post-MVP features require roadmap + feature spec updates  
- Stack/data contract changes require an ADR  

## 12. Acceptance (sign-off)

MVP is accepted when section 5.3 criteria are met and product owner confirms the validation question in the product overview is answered positively with live data.
