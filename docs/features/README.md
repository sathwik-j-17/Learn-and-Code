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
