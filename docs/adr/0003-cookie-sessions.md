# ADR 0003 — Cookie sessions for V2 Layer-1 identity

## Status

Accepted — 2026-03-21

## Context

V2 needs register / login / logout / `GET /me` for a same-origin SPA (Render serves API + built React together; local Vite can proxy `/api`). Options were opaque server sessions in HttpOnly cookies, JWT access + refresh (often in `localStorage`), or a hybrid.

We need revocation on logout, no tokens readable by JavaScript, and a small first slice without OAuth or email verification.

## Decision

Use **opaque server-side sessions** stored in MongoDB, delivered as a single **HttpOnly** cookie (`radar_session`).

| Concern | Choice |
|---|---|
| Proof of login | Random token (`secrets.token_urlsafe`); store **hash only** in `sessions` |
| Cookie | `HttpOnly`, `SameSite=Lax`, `Secure` in production, `Path=/` |
| Lifetime | 14 days (`SESSION_TTL_DAYS`) |
| Password storage | Argon2id (`argon2-cffi`) |
| SPA access | Never put the session token in `localStorage` or JS-readable storage |

Local dev: Vite proxies `/api` to the backend so the browser treats the SPA and API as same-origin and cookies work with `SameSite=Lax`.

## Consequences

- Logout can revoke immediately by deleting/revoking the session row.
- No JWT library in Layer-1; access is a DB lookup per authenticated request (fine at current scale).
- CSRF: `SameSite=Lax` plus Origin checks on mutating auth routes against `CORS_ORIGINS`.
- A later move to short-lived JWT + refresh would be a new ADR; not required for Layer-1 exit criteria.
