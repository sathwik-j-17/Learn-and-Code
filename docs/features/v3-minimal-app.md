# V3 — Minimal app (mobile-first)

**Status:** `planned`  
**Depends on:** V2 auth (for sync + push tokens)  
**Related product idea:** daily habit surface — open, scan, leave

## 1. Problem & goals

Web desktop feed is fine for V1/V2. V3 makes the product a **minimal daily app**:

- Fast to open
- Easy to scan on a phone
- Optional push for rare high-value items
- Installable without forcing a full native rewrite first

**Principle:** Prefer PWA first. Native shells only if PWA cannot meet push/share requirements.

## 2. User stories

- As a user, I install “AI Knowledge Radar” to my home screen.
- As a user, I scroll a compact feed on mobile and open a deep dive bottom sheet.
- As a user, I opt into push for “must know” model releases only — not every item.
- As a user, I share a link into the app (reel URL / article) — handoff to V4 intake.

## 3. Functional requirements

### 3.1 PWA baseline

| Capability | Requirement |
|---|---|
| Web app manifest | name, icons, theme, `standalone` |
| Service worker | App shell cache; network-first for feed API |
| Offline | Show last cached feed + explicit stale banner |
| Responsive UI | Single column; detail as sheet/drawer |
| Performance | LCP-friendly; avoid heavy client bundles |

### 3.2 Minimal UX

First viewport should feel like one composition (brand + feed), not a dashboard:

- Brand / product name visible
- Feed list
- One primary action (refresh / open settings)
- No clutter: no stats strips, no multi-widget chrome

Card density optimized for thumb scrolling; “Why it matters” remains visible without opening detail.

### 3.3 Push notifications

- Opt-in only
- Store `push_subscription` per user/device
- Server sends only when discovery `rank_score` / importance ≥ threshold OR admin “breaking” flag
- Deep link opens discovery detail
- Quiet hours honored from user prefs (timezone from V2)

### 3.4 Optional native wrapper (later)

If PWA push is insufficient on iOS:

- Expo/React Native thin client calling same `/api/v1`
- No business logic duplication — API remains source of truth

### 3.5 APIs (proposed)

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/v1/me/devices` | Register push subscription |
| DELETE | `/api/v1/me/devices/{id}` | Unregister |
| GET | `/api/v1/feed` | Same as V2; mobile client |
| Internal | notification worker | Select + send pushes |

## 4. Non-functional

- Battery/network considerate: cache ETags / `If-None-Match` on feed
- Accessibility: tap targets, contrast, screen reader labels on cards
- Privacy: push tokens encrypted at rest if required by policy
- Analytics: opens from push vs organic (privacy-preserving)

## 5. Dependencies

| Dependency | Why |
|---|---|
| Web Push (VAPID) | Browser push |
| `web-push` (Node) or Python equivalent | Send pushes |
| Icon set / manifest assets | Install UX |
| Optional Expo | Native wrapper |

## 6. Implementation notes

- Extend `frontend/` with manifest + SW (Vite PWA plugin is a candidate)
- Keep API contract stable — mobile must not need special endpoints beyond devices
- Feature flags: `PWA_ENABLED`, `PUSH_ENABLED`

## 7. Test plan

- Lighthouse PWA checks (installable, SW registered)
- Offline: kill network → shell + cached feed render
- Push: dry-run worker against test subscription
- Visual: mobile viewport screenshots for feed + detail sheet

## 8. Exit criteria

- [ ] App installable on Android Chrome; documented iOS limitations
- [ ] Feed usable one-handed; detail reachable in ≤2 taps
- [ ] Push opt-in works; unauthenticated users are not spammed
- [ ] Offline banner + last feed available
- [ ] No regression of desktop web

## 9. Out of scope

- Full social network mobile UX
- Offline LLM generation
- App Store launch requirement for V3 (can be V3.1)

## 10. Open questions

- Is Expo required in V3 or only if iOS push is a hard requirement?
- Minimum importance score for push?
