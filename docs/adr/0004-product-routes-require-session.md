# ADR 0004 — Product routes require a session

## Status

Accepted — 2026-12-27

## Context

ADR 0003 added register / login / refresh / logout, but the feed, search, summarize, deep-dive and chat stayed public. A signed-out caller could spend LLM budget and hit metered web search. The selected implementation plan makes product use account-only. Session mechanism stays JWT access + rotating refresh cookies.

## Decision

Every reader feature requires a valid `radar_access` cookie. `CurrentUser` is the only gate.

| Surface | Rule |
|---|---|
| Register, login, refresh, logout, auth policy, `/health` | Public |
| Feed, search, item detail, related papers, summarize, deep-dive, chat, `/api/v1/ask/*`, discoveries, `/me` | Valid access cookie; otherwise `401` `{ "detail": "Not authenticated" }` |
| Pipeline / ops | `X-Pipeline-Token` when configured; not a user session |
| Static SPA assets | Public so login can load |

Mutating product POSTs reuse the shared Origin check from auth. Chat, summary, search and web search limits are keyed by both `ip:{addr}` and `user:{id}`.

The SPA shows a boot state, then login or register when there is no session. Product `fetch` retries once after a silent refresh on `401 Not authenticated`. Auth routes are excluded from that retry so login and refresh cannot loop.

## Consequences

- Curl or scripts that read the feed must log in and send cookies.
- Operator ingest stays independent of user accounts.
- Disabled users are treated as signed out.
- Docs and testers can no longer assume an anonymous public feed.
