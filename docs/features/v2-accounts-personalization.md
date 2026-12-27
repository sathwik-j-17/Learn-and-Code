# V2 — Accounts, authentication, authorization & personalization

**Status:** `in_progress` (Layer-1 identity done. Product routes require a session — [ADR 0004](../adr/0004-product-routes-require-session.md). Next selected slices: [bookmarks](./now-03-bookmarks.md), [thumbs](./now-04-thumbs.md))  
**Depends on:** V1 live feed useful enough to personalize  
**Unlocks:** V3 push sync, V4 UGC authorship, V5 user-scoped chat

## 1. Problem & goals

V1 is single-tenant / anonymous. V2 makes the product multi-user:

- Secure identity (authentication)
- Safe access control (authorization)
- User-specific feed state and preferences (personalization)

Without turning the feed into an infinite recommendation rabbit hole.

## 2. User stories

- As a new user, I can register and log in.
- As a returning user, my bookmarks and topic prefs sync across devices.
- As a user interested in Agents + RAG, my feed prioritizes those categories.
- As a moderator, I can hide abusive UGC (roles used heavily in V4).
- As an admin, I can disable a user or rotate client credentials.

## 3. Functional requirements

### 3.1 Authentication (AuthN)

| Capability | Requirement |
|---|---|
| Register | Email + password (min length 10); optional OAuth later (Google/GitHub) |
| Login | Issue JWT access + rotating refresh; set HttpOnly cookies |
| Logout | Revoke refresh token + clear both cookies |
| Password reset | Email link flow (provider TBD; deferred past Layer-1) |
| Session | Access JWT (`radar_access`, 30m) + refresh (`radar_refresh`, 14d, hash in Mongo) ([ADR 0003](../adr/0003-jwt-cookie-auth.md)) |

**Store:** password hashes with Argon2id. Never store plaintext.

### 3.2 Authorization (AuthZ)

Roles:

| Role | Permissions |
|---|---|
| `user` | Read feed, manage own prefs/bookmarks, create own posts (V4), use chat (V5) |
| `moderator` | Hide/approve UGC, view reports |
| `admin` | Manage users, sources, feature flags, pipeline ops |

Rules:

- Users can only mutate their own profile/bookmarks unless elevated.
- Admin routes require `admin` role.
- Product feed, search, summarize and chat require a signed-in account ([now-01](./now-01-mandatory-login.md)). Personalized fields still require auth.

### 3.3 User profile & preferences

Fields (minimum):

- `id`, `email`, `display_name`, `role`
- `interested_topics[]` (Agents, RAG, Models, Research, Developer Tools, Infrastructure, Product, …)
- `timezone`, `digest_cadence` (none/daily/weekly — delivery in V6)
- `created_at`, `updated_at`, `disabled`

### 3.4 Personalization

1. **Topic filter / boost** — ranker multiplies category affinity
2. **Read state** — mark read / unread
3. **Bookmarks / read-later**
4. **Feedback** — optional thumbs up/down → soft rank adjustment
5. **Hide source types** — e.g. mute GitHub trending noise

Keep ranking **transparent**: document formula in code comments + this spec. No black-box recommender in V2.

Suggested personalized score:

```text
final = base_rank_score
      * (1 + topic_boost)      # 0..0.5
      * (1 + feedback_boost)   # small
      * recency_already_in_base
```

Still enforce max feed size and diversity caps.

### 3.5 APIs (proposed)

| Method | Path | Auth | Purpose |
|---|---|---|---|
| POST | `/api/v1/auth/register` | public | Create user + access/refresh cookies |
| POST | `/api/v1/auth/login` | public | Access + refresh cookies |
| POST | `/api/v1/auth/refresh` | refresh cookie | Rotate refresh + new access JWT |
| POST | `/api/v1/auth/logout` | cookie | Revoke refresh |
| GET | `/api/v1/auth/policy` | public | Password min length for the register form |
| GET | `/api/v1/me` | user | Profile (prefs PATCH later) |
| GET | `/api/v1/feed` | user | Ranked feed; session required |
| GET/POST/DELETE | `/api/v1/me/bookmarks` | user | Bookmarks (later) |
| PUT | `/api/v1/me/discoveries/{id}/state` | user | read/feedback (later) |

## 4. Non-functional

- Rate-limit auth endpoints (brute force)
- Secure cookies if cookie session chosen (`HttpOnly`, `Secure`, `SameSite`)
- CORS locked to known frontends
- Audit log for admin actions
- PII minimization; document retention

## 5. Data model additions

```text
users
  id, email, password_hash, display_name, role, prefs, timestamps, disabled

refresh_tokens
  id, user_id, token_hash, expires_at, created_at, revoked_at

user_discovery_state   (later)
  user_id, discovery_id, read_at, bookmarked_at, feedback (-1|0|1)
```

Indexes: unique email; unique `token_hash`; `(user_id, discovery_id)` unique when bookmarks land.

## 6. UI / UX

- Login / register screens
- Settings: topics multi-select, muted sources
- Bookmark icon on cards; “Saved” tab
- Unauthenticated users still see global ranked feed

## 7. Dependencies

| Dependency | Why |
|---|---|
| `argon2-cffi` | Argon2id password hashing |
| `PyJWT` | Access JWT (`HS256`) |
| Email provider (Resend/SES/Postmark) | Password reset (deferred) |
| Frontend auth | HttpOnly access/refresh cookies via `credentials: "include"`; silent refresh on 401; Vite `/api` proxy in dev |

See also [dependencies.md](../dependencies.md).

## 8. Implementation notes

- Add `User` domain entity + `UserRepository` port
- Keep AuthZ checks in application layer or dedicated policy service — not scattered in routers only
- Do not put password hashes on Discovery documents
- Feature flag: `PERSONALIZATION_ENABLED`

Suggested packages:

- `backend/app/domain/user.py`
- `backend/app/application/auth.py`, `preferences.py`
- `backend/app/adapters/persistence/users.py`
- `backend/app/api/v1/auth.py`, `me.py`
- `frontend/src/pages/LoginPage.tsx`, `SettingsPage.tsx`, `auth/`

## 9. Test plan

- Unit: password hash verify; ranker topic boost math
- API: register → login → access protected route; forbidden for wrong role
- API: bookmarks CRUD isolation between users
- Frontend: auth gate + logged-out feed still works

## 10. Exit criteria

### Layer-1 identity (this slice)

- [x] Register/login/logout/refresh work end-to-end (JWT + refresh in HttpOnly cookies)
- [x] Valid access JWT required for `GET /api/v1/me`
- [x] Role stored on user and in access JWT claims; admin routes still deferred
- [x] Security basics: hashed passwords, rate-limited login, no secrets in responses
- [x] Unauthenticated feed still works

### Full V2 (later)

- [ ] Topic prefs change feed ordering in a documented way
- [ ] Bookmarks persist per user
- [ ] Role checks enforced on admin/moderator routes (even if UI not ready)

## 11. Out of scope

- Full OAuth social login (nice-to-have follow-up)
- Team/org accounts
- Complex ML recommenders
- Billing / subscriptions
- Putting JWTs in `localStorage` (cookies only; see ADR 0003)
- Email verification / password reset (deferred)

## 12. Open questions

- ~~Cookie session vs bearer JWT for SPA?~~ → JWT access + refresh in HttpOnly cookies ([ADR 0003](../adr/0003-jwt-cookie-auth.md))
- Email verification required before feed personalization?
