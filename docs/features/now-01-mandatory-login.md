# Slice 1 — Mandatory login for product features

**Status:** `planned`  
**Depends on:** V2 Layer-1 identity ([ADR 0003](../adr/0003-jwt-cookie-auth.md))  
**Next:** [Slice 2 — user chat threads](./now-02-user-chat-threads.md)  
**Plan index:** [now-implementation-plan.md](./now-implementation-plan.md)

## 1. Problem & goals

Today register/login exist, but almost every product endpoint is public. A signed-out visitor can load the feed, search, spend LLM budget on summarize / deep-dive / chat, and hit web search.

This slice makes the product account-only:

- A signed-out user can register, log in, refresh, or log out
- Every reader feature requires a valid access cookie
- Operator pipeline/ops stay on `X-Pipeline-Token`, not on user login

This is an intentional change from the earlier “public feed stays anonymous” rule.

## 2. User stories

- As a visitor, I land on login or register. I do not see the feed until I have an account session.
- As a returning user, opening the app restores my session (access cookie, or silent refresh) and then shows the feed.
- As a signed-in user, I can use feed, search, item detail, summarize, deep-dive, related papers, and chat.
- As a signed-out caller, product API routes return `401`.
- As an operator, I can still trigger ingest with `X-Pipeline-Token`.

## 3. Functional requirements

### 3.1 Public vs protected

**Public (no user cookie):**

| Method | Path | Why |
|---|---|---|
| GET | `/health` | Liveness |
| GET | `/api/v1/auth/policy` | Register form min password length |
| POST | `/api/v1/auth/register` | Create account |
| POST | `/api/v1/auth/login` | Start session |
| POST | `/api/v1/auth/refresh` | Rotate refresh, new access cookie |
| POST | `/api/v1/auth/logout` | Revoke refresh, clear cookies |

**User session required (`CurrentUser` → 401 if missing):**

| Method | Path |
|---|---|
| GET | `/api/v1/me` (already required) |
| GET | `/api/v1/feed` |
| GET | `/api/v1/search` |
| POST | `/api/v1/search/web` |
| GET | `/api/v1/search/web/quota` |
| GET | `/api/v1/items/{item_id}` |
| GET | `/api/v1/items/{item_id}/related` |
| POST | `/api/v1/items/{item_id}/summarize` |
| POST | `/api/v1/items/{item_id}/deep-dive` |
| POST | `/api/v1/items/{item_id}/chat` |
| POST | `/api/v1/chat` |
| GET | `/api/v1/discoveries/{discovery_id}` |

**Operator secret, unchanged:**

| Method | Path |
|---|---|
| POST | `/api/v1/pipeline/run` |
| GET | `/api/v1/ops/runs` |
| GET | `/api/v1/ops/usage` |

Static frontend assets stay reachable so the login page can load. The SPA then refuses to render product pages without a session.

### 3.2 Session behaviour

- Keep `radar_access` (JWT, ~30 min) and `radar_refresh` (opaque, ~14 days) as HttpOnly cookies.
- `CurrentUser` already verifies the access JWT and loads the user. Reuse it. Do not add a second auth scheme.
- Disabled users stay unauthenticated (`get_current_user` already returns `None`).
- Access cookie expired + refresh cookie valid: frontend silent-refreshes once, then retries.
- Refresh fails: treat as signed out.

### 3.3 CSRF / Origin

Auth POSTs already reject a foreign `Origin`. After this slice, product routes also use cookies, so mutating product POSTs must apply the same Origin check:

- `POST /api/v1/search/web`
- `POST /api/v1/items/{id}/summarize`
- `POST /api/v1/items/{id}/deep-dive`
- `POST /api/v1/items/{id}/chat`
- `POST /api/v1/chat`

GET routes rely on `SameSite=Lax` plus cookie auth.

Move `_check_origin` out of `auth.py` into a shared helper (for example `app/api/deps.py` or `app/api/origin.py`) so routes and auth share one implementation.

### 3.4 Rate limits

Keep the existing per-IP windows. Also key expensive limits by `user.id` once the user is known, so one account cannot rotate IPs to bypass chat/summary caps. Global `LLM_DAILY_TOKEN_CAP` stays as it is.

Suggested keys:

- Chat: `user:{id}` **and** still `ip:{addr}` (both must allow)
- Summary / deep-dive cache miss: same pair
- Search / web search: same pair

### 3.5 Frontend gate

- While `AuthContext` is loading, show a short boot state. Do not flash the feed.
- No user → login (or register). `HomePage` does not mount.
- User present → home as today.
- Visiting `/` signed out goes to login. After login, go home.
- Logout clears the session and returns to login.
- Product `fetch` already uses `credentials: 'include'`. Add a shared 401 handler: silent refresh once, retry once, then treat as signed out.

## 4. Non-functional

- No tokens in `localStorage` or JS-readable storage.
- 401 body stays `{ "detail": "Not authenticated" }`.
- Tests still run without a real browser; API tests send cookies.
- Production still requires Secure cookies and a non-default `JWT_SECRET`.

## 5. Data model

No new collections. Reuse `users` and `refresh_tokens`.

## 6. API contract change

Unauthenticated product call:

```http
HTTP/1.1 401 Unauthorized
{ "detail": "Not authenticated" }
```

Authenticated call: same request/response bodies as today.

## 7. UI / UX

- Default signed-out screen: login.
- Top bar on home still shows display name + Log out.
- Operator tools stay hidden unless the existing operator flag is on **and** the user is signed in. Pipeline calls still need the pipeline token when configured.

## 8. Implementation notes

### Backend

| File | Change |
|---|---|
| `backend/app/api/deps.py` | Keep `CurrentUser`. Add shared origin check. Optional helper `rate_limit_keys(request, user)`. |
| `backend/app/api/v1/auth.py` | Use the shared origin helper. |
| `backend/app/api/v1/routes.py` | Add `user: CurrentUser` to every product handler. Apply origin check on mutating POSTs. Pass `user` into rate-limit keys. |
| `backend/tests/conftest.py` | Add `auth_client` fixture: register or login, keep cookies. |
| `backend/tests/test_api.py` and other route tests | Call through `auth_client`. Add explicit unauthenticated 401 tests. |
| `backend/tests/test_auth.py` | Keep covering public auth routes. |

Do **not** put auth checks only in React. The API is the gate.

### Frontend

| File | Change |
|---|---|
| `frontend/src/App.tsx` | If `!loading && !user`, render login (unless already on register). |
| `frontend/src/auth/path.ts` | Optional: signed-out `/` maps to login. |
| `frontend/src/api/client.ts` | On 401, one refresh + retry. |
| `frontend/src/pages/HomePage.tsx` | Assume a session; still show the user chip. |
| `frontend/src/pages/HomePage.test.tsx` | Mock a signed-in user. Add a signed-out App test. |
| Existing auth tests | Keep login/register flows. |

### Docs to update in the same slice

- `docs/architecture.md` Auth paragraph (public feed is no longer true)
- `docs/adr/0003-jwt-cookie-auth.md` consequences, or a new ADR 0004 “product routes require a session”
- `README.md` status blurb
- `docs/features/v2-accounts-personalization.md` Layer-1 note that feed is no longer public

## 9. Test plan

**API**

- Each product route returns 401 with no cookie
- Same route returns 200/expected status after login
- Disabled user cannot use product routes
- Foreign Origin on a product POST returns 403
- `/health` and `/api/v1/auth/login` stay public
- Pipeline still requires `X-Pipeline-Token` when set

**Frontend**

- Signed-out `/` shows login
- Signed-in user sees the feed
- Product 401 triggers one refresh attempt
- Logout returns to login

**Manual**

- Open the app in a private window → login
- Register → feed loads
- Reload → still signed in
- Clear cookies → login again
- `curl` feed without cookies → 401

## 10. Exit criteria

- [ ] Every product API route in §3.1 returns 401 without a valid access cookie
- [ ] Signed-out UI cannot reach the feed
- [ ] Signed-in UI still supports feed, search, summarize, chat
- [ ] Silent refresh still restores a session when the access cookie expired
- [ ] Origin check covers mutating product POSTs
- [ ] Existing auth tests pass; product tests authenticate first
- [ ] Docs no longer say the feed is public

## 11. Out of scope

- Bookmarks, thumbs, chat persistence (later slices)
- Role-gated admin UI
- Password reset, OAuth, email verification
- Requiring login for `/health` or static assets

## 12. Open questions

None. Session mechanism stays ADR 0003. Product access is account-only.
