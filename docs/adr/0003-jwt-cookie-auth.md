# ADR 0003 — JWT access + rotating refresh in HttpOnly cookies

## Status

Accepted — 2026-12-22

## Context

V2 Layer-1 needs register / login / logout / refresh / `GET /me` for a same-origin SPA (the API can serve the built React app on the same origin; local Vite proxies `/api`). Access proofs must be short-lived, logout must revoke the long-lived credential, and tokens must not be readable by JavaScript (`localStorage` is rejected).

## Decision

Use a **short-lived JWT access token** plus a **rotating opaque refresh token**, both delivered as **HttpOnly** cookies.

| Concern | Choice |
|---|---|
| Access | JWT (`HS256`) with claims `sub`, `role`, `iat`, `exp`; TTL 30 minutes (`JWT_ACCESS_TTL_MINUTES`) |
| Access cookie | `radar_access`, `HttpOnly`, `SameSite=Lax`, `Secure` in production |
| Refresh | Random token (`secrets.token_urlsafe`); store **SHA-256 hash only** in `refresh_tokens` |
| Refresh cookie | `radar_refresh`; TTL 14 days (`REFRESH_TTL_DAYS`); rotated on each refresh |
| Signing secret | `JWT_SECRET` (long random value; never commit). Production refuses the public default |
| Password storage | Argon2id (`argon2-cffi`) |
| SPA access | Never put tokens in `localStorage` or JS-readable storage |

`GET /me` verifies the access JWT, then loads the user by `sub`. Refresh atomically consumes the DB hash, issues a new pair, and treats a later replay of a rotated token as reuse (revoke remaining refresh tokens for that user). A short grace window lets concurrent tabs lose the race without wiping the winning session. Logout revokes the refresh token and clears both cookies.

Local dev: Vite proxies `/api` so cookies stay same-origin with `SameSite=Lax`. Auth POSTs accept the request's own origin, including `X-Forwarded-Proto` / `X-Forwarded-Host` when `TRUST_PROXY_HEADERS` is enabled behind a reverse proxy.

## Consequences

- Access checks are signature + expiry (plus a user lookup); no session-row read on every request.
- Logout and refresh reuse can revoke the refresh credential immediately via Mongo.
- CSRF: `SameSite=Lax` plus Origin checks on mutating auth routes against the request origin or `CORS_ORIGINS`.
- The frontend retries `/me` once after a silent `POST /api/v1/auth/refresh` on `401`.
- Failed refresh leaves cookies in place so a slower concurrent tab cannot clear a session another tab just renewed.
- Product routes later required a session; see [ADR 0004](./0004-product-routes-require-session.md).
