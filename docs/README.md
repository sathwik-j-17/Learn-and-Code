# Documentation index

Start here if you are contributing to AI Knowledge Radar.

## Reading order for new engineers

1. **[End goal / final product](./vision-end-state.md)** — what “done” looks like  
2. **[SOW & MVP](./sow-mvp.md)** — scope of work, what is in/out of MVP  
3. **[Initial requirements](./requirements.md)** — FR/NFR baseline IDs  
4. **[Concept & app flows](./app-flow.md)** — user journeys + system pipelines  
5. **[Roadmap](./roadmap.md)** — V1–V7 delivery order  
6. **[Architecture](./architecture.md)** + **[Code map](./engineering/code-map.md)** — how code is structured  
7. Feature spec for the version you will work on → [features/](./features/README.md)  
8. **[Contributing](./contributing.md)** + **[Dependencies](./dependencies.md)**  

Optional depth: [product overview](../ai_knowledge_radar_project_overview.md), [research findings](../research/v1_research_findings.md).

---

## Alignment (start here)

| Doc | Audience | Purpose |
|---|---|---|
| [vision-end-state.md](./vision-end-state.md) | Everyone | Final product look, perfect day, non-goals |
| [sow-mvp.md](./sow-mvp.md) | Everyone | Statement of Work + MVP in/out + acceptance |
| [requirements.md](./requirements.md) | Everyone | Initial functional & non-functional requirements |
| [app-flow.md](./app-flow.md) | Everyone | Concept, user journeys, system/data flows |

## Product & planning

| Doc | Audience | Purpose |
|---|---|---|
| [Product overview](../ai_knowledge_radar_project_overview.md) | Everyone | Original vision & principles |
| [Roadmap](./roadmap.md) | Everyone | Versioned delivery plan (V1–V7) |
| [Feature specs](./features/README.md) | Engineers | Detailed per-version requirements |
| [Current implementation plan](./features/now-implementation-plan.md) | Engineers | Next slices, in order, with a POA each |
| [Research findings](../research/v1_research_findings.md) | Backend / product | Competitor & pipeline research |

## Engineering

| Doc | Audience | Purpose |
|---|---|---|
| [Architecture](./architecture.md) | Engineers | Layers, entities, data flow |
| [Code map](./engineering/code-map.md) | Engineers | Where code lives; extension points |
| [Dependencies](./dependencies.md) | Engineers | Runtime, third-party, future deps |
| [NFRs](./nfrs.md) | Engineers | Reliability, security, cost, testability |
| [Contributing](./contributing.md) | Engineers | How to propose and ship work |
| [ADR 0001 — stack](./adr/0001-stack-choices.md) | Engineers | Initial stack decisions |
| [ADR 0002 — raw feed & lazy summaries](./adr/0002-raw-feed-lazy-summaries.md) | Engineers | No LLM at ingest; summary on open; live sources |
| [ADR 0003 — JWT cookie auth](./adr/0003-jwt-cookie-auth.md) | Engineers | Access + refresh cookies |
| [ADR 0004 — product session](./adr/0004-product-routes-require-session.md) | Engineers | Feed, search, summarize and chat require login |
| [ADR 0005 — chat threads](./adr/0005-server-owned-chat-threads.md) | Engineers | Chat transcripts are stored per user as turns; the model sees a summary plus recent raw turns |
| [ADR 0006 — bookmarks and feedback](./adr/0006-private-bookmarks-and-feedback.md) | Engineers | Private per-user saves and thumbs; thumbs only nudge that reader's feed |
| [ADR 0007 — ask paper and concept](./adr/0007-ask-paper-and-concept.md) | Engineers | Id-only arXiv lookup, pasted papers join the feed, paper and concept threads |

## Package READMEs

| Doc | Purpose |
|---|---|
| [Backend](../backend/README.md) | Install, run, test API |
| [Frontend](../frontend/README.md) | Install, run, test UI |
| [Root README](../README.md) | Quick start |
