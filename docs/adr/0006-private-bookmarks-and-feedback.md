# ADR 0006 — Bookmarks and thumbs are private per-user item state

## Status

Accepted — 2026-12-28

## Context

Readers wanted to keep items for later and tell the radar which items they found useful. Raw items and summaries are shared by every reader, so personal state cannot live on those documents.

## Decision

- Bookmarks live in `bookmarks` and votes in `item_feedback`. Each is unique on `(user_id, item_id)`, where `item_id` is the raw item id.
- Every read and write filters `user_id` from the session. Routes sit under `/api/v1/me/...`, and mutating routes check `Origin`.
- Saving is idempotent. Removing a bookmark or clearing a vote deletes the document and succeeds even when nothing was stored.
- Card responses (feed, local search, web search, item detail, Saved) carry that reader's `bookmarked` and `feedback`.
- Bookmarks never change ranking. Saved is newest bookmark first and capped at 100 items.
- Thumbs only reorder the reader's own feed over the same candidate pool, before the per-source caps:

```text
final = clamp(base * (1 + feedback_boost), 0, 1)
feedback_boost = +0.08 for up, -0.12 for down, 0 otherwise
```

- Search keeps its relevance order.

## Consequences

- Personal state follows the account across sessions and devices.
- There are no public counts and no shared or learned recommender.
- The UI updates icons at once and applies the new feed order on the next load.
- A bookmark whose raw item is gone is left out of Saved.
