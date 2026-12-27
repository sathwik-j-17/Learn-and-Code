# Feature specifications

Each file is a contract for engineers: problem, requirements, data model, APIs, UI, dependencies, acceptance criteria, and out-of-scope.

| Spec | Version | Theme |
|---|---|---|
| [v1-discovery-core.md](./v1-discovery-core.md) | V1 | Collect, explain, ranked feed |
| [v2-accounts-personalization.md](./v2-accounts-personalization.md) | V2 | Auth, authz, user prefs, bookmarks |
| [v3-minimal-app.md](./v3-minimal-app.md) | V3 | PWA / minimal mobile app, push |
| [v4-instagram-and-ugc.md](./v4-instagram-and-ugc.md) | V4 | Reel links, user posts, IG inbound |
| [v5-research-and-chat.md](./v5-research-and-chat.md) | V5 | Papers, chatbot, ask concept/paper |
| [v6-trends-and-companion.md](./v6-trends-and-companion.md) | V6 | Trends, briefings, digests |
| [v7-scaling-platform.md](./v7-scaling-platform.md) | V7 | Scale, queues, SLOs, cost control |

## Current implementation slices (do these next, in order)

| Spec | Slice | Theme |
|---|---|---|
| [now-implementation-plan.md](./now-implementation-plan.md) | — | Selected work, order, decisions |
| [now-01-mandatory-login.md](./now-01-mandatory-login.md) | 1 | Product features require a signed-in user |
| [now-02-user-chat-threads.md](./now-02-user-chat-threads.md) | 2 | Per-user chat history and model context |
| [now-03-bookmarks.md](./now-03-bookmarks.md) | 3 | Bookmarks / read-later |
| [now-04-thumbs.md](./now-04-thumbs.md) | 4 | Private thumbs up/down + small feed nudge |
| [now-05-ask-paper.md](./now-05-ask-paper.md) | 5 | Paste an arXiv id/URL → grounded brief |
| [now-06-ask-concept.md](./now-06-ask-concept.md) | 6 | Ask a concept → definition + related items |

## Spec template (use for new features)

When adding a feature outside these versions, copy this structure:

1. Status / owners
2. Problem & goals
3. User stories
4. Functional requirements
5. Non-functional requirements
6. Data model
7. API / events
8. UI / UX
9. Dependencies & legal
10. Implementation notes (code touchpoints)
11. Test plan
12. Acceptance / exit criteria
13. Out of scope
14. Open questions

## Status labels

- `planned` — not started
- `in_progress` — active development
- `skeleton` — structure exists, incomplete
- `done` — exit criteria met
- `blocked` — waiting on dependency / legal / decision
