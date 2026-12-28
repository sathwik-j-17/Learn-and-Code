# Current slice — implementation plan

**Status:** `done` (slices 1–6 done)  
**Intent:** Ship the selected features one after another. Each slice has its own POA. Do not start a slice until the previous slice’s exit criteria pass.

This plan is the working contract for the next implementation round. Broader V2–V7 ideas that were **not** selected stay later.

## Selected work

| Order | Slice | POA | Depends on |
|---|---|---|---|
| 1 | Mandatory login for product features | [now-01-mandatory-login.md](./now-01-mandatory-login.md) | Existing Layer-1 auth (ADR 0003) |
| 2 | Per-user chat threads, history, context | [now-02-user-chat-threads.md](./now-02-user-chat-threads.md) | Slice 1 |
| 3 | Bookmarks / read-later | [now-03-bookmarks.md](./now-03-bookmarks.md) | Slice 1 |
| 4 | Thumbs up/down | [now-04-thumbs.md](./now-04-thumbs.md) | Slice 1 |
| 5 | Ask this paper | [now-05-ask-paper.md](./now-05-ask-paper.md) | Slices 1 and 2 |
| 6 | Ask this concept | [now-06-ask-concept.md](./now-06-ask-concept.md) | Slices 1 and 2 |

Slice 3 and 4 can start after slice 1. Keep the order above unless we explicitly reorder. Slices 5 and 6 wait for server-owned chat so they can open a saved thread.

## Decisions already made

- Product use requires a signed-in account. Login and register stay public.
- Cookie JWT + refresh from [ADR 0003](../adr/0003-jwt-cookie-auth.md) stay the only session mechanism.
- Chat history lives on the server, keyed by user. The browser tab is not the source of truth.
- The model sees a running summary, recent raw turns, and freshly rebuilt grounding. It does not see the full archive.
- Summaries and deep-dives stay one shared cache per item. Personal data is bookmarks, thumbs, and chat.
- Ask-paper uses arXiv id / URL. PDF upload stays later.
- Ask-concept returns a short definition plus related radar items, then continues in a saved thread.

## Intentionally later

Topic prefs, personalized topic ranking, PWA/push, Instagram/UGC, Papers with Code, PDF parse/upload, streaming chat, trends, briefings, email, workers/Redis, and per-user LLM budget.

## How to implement

1. Read the POA for the current slice.
2. Implement only that slice.
3. Run backend + frontend tests listed in the POA.
4. Mark the slice exit criteria, then start the next POA.

If a slice changes a lasting data contract or security rule, add an ADR in the same change (`docs/adr/`).

## Current baseline (already shipped)

- Register / login / logout / refresh / `GET /api/v1/me` with HttpOnly cookies
- Feed, search, summarize, deep-dive, post chat and library chat require a signed-in session
- Chat history is stored per user in Mongo; the Ask panel sends only the new question
- Ranked raw feed; summary on open; optional meaning search
- Private bookmarks under Saved and private thumbs that nudge the reader's feed
- Ask this paper opens any arXiv id or URL with a summary and a saved paper thread
- Ask this concept returns a cited definition and related items on a saved concept thread
