# ADR 0003 — JWT access + rotating refresh in HttpOnly cookies

## Status

Accepted — 2026-12-22

## Context

V2 Layer-1 needs register / login / logout / refresh / `GET /me` for a same-origin SPA (Render serves API + built React together; local Vite proxies `/api`). Access proofs must be short-lived, logout must revoke the long-lived credential, and tokens must not be readable by JavaScript (`localStorage` is rejected).

## Decision

Use a **short-lived JWT access token** plus a **rotating opaque refresh token**, both delivered as **HttpOnly** cookies.

| Concern | Choice |
|---|---|
| Access | JWT (`HS256`) with claims `sub`, `role`, `iat`, `exp`; TTL 30 minutes (`JWT_ACCESS_TTL_MINUTES`) |
| Access cookie | `radar_access`, `HttpOnly`, `SameSite=Lax`, `Secure` in production |
| Refresh | Random token (`secrets.token_urlsafe`); store **SHA-256 hash only** in `refresh_tokens` |
| Refresh cookie | `radar_refresh`; TTL 14 days (`REFRESH_TTL_DAYS`); rotated on each refresh |
| Signing secret | `JWT_SECRET` (long random value; never commit) |
| Password storage | Argon2id (`argon2-cffi`) |
| SPA access | Never put tokens in `localStorage` or JS-readable storage |

`GET /me` verifies the access JWT, then loads the user by `sub`. Refresh validates the DB hash, revokes the old row, and issues a new pair. Logout revokes the refresh token and clears both cookies.

Local dev: Vite proxies `/api` so cookies stay same-origin with `SameSite=Lax`.

## Consequences

- Access checks are signature + expiry (plus a user lookup); no session-row read on every request.
- Logout and refresh reuse can revoke the refresh credential immediately via Mongo.
- CSRF: `SameSite=Lax` plus Origin checks on mutating auth routes against `CORS_ORIGINS`.
- The frontend retries `/me` once after a silent `POST /api/v1/auth/refresh` on `401`.
