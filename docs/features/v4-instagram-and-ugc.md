# V4 — Instagram reel intake & user-generated posts

**Status:** `planned`  
**Depends on:** V2 identity + moderator roles  
**Phases:** A (paste + UGC) → B (branded IG account inbound)

## 1. Problem & goals

Useful AI signal increasingly appears as short video (Instagram Reels / similar). Users also want to contribute finds. V4 extends intake beyond scheduled collectors while protecting signal quality.

### Goals

1. Paste an AI-related reel/video link → extract → grounded summary → discovery card
2. Let authenticated users share news as posts
3. Moderate UGC so the feed does not become spam
4. Later: operate a newsletter Instagram presence; inbound shares appear as **Shared from reel**

## 2. User stories

- As a user, I paste `https://www.instagram.com/reel/...` and get a Radar-style explanation in my feed.
- As a user, I share an article URL with optional note; it becomes a candidate discovery.
- As a reader, I see attribution: “Shared by @alex” or “From Instagram reel”.
- As a moderator, I review reported items and hide junk.
- As the product, when someone shares a reel to our IG account, it lands in-app tagged **Shared from reel**.

## 3. Phase A — Reel link paste

### 3.1 Functional requirements

1. UI input: “Add from Instagram reel” (also accept generic short-video URLs if extractable)
2. Backend validates URL allowlist (instagram.com / instagr.am initially)
3. Extractor port fetches available metadata:
   - caption / description
   - author handle
   - thumbnail (URL only; do not hotlink forever without cache policy)
   - transcript if legally/technically available; otherwise caption-only with explicit uncertainty
4. Run through existing explain pipeline → `Discovery` with:
   - `source_type = instagram_reel`
   - `intake_channel = user_paste`
   - `submitted_by_user_id`
5. Deduplicate against existing URL / content hash
6. Default visibility: **private to submitter** OR **pending moderation** before global feed (product choice — recommend pending for public, immediate for personal “My submissions”)

### 3.2 Constraints (critical)

Instagram does not provide a simple public “get reel transcript” API for arbitrary URLs. Engineers must choose an approach and document it in an ADR:

| Approach | Pros | Cons |
|---|---|---|
| Official Meta Graph API (user-owned media) | Compliant | Cannot fetch arbitrary third-party reels easily |
| oEmbed / public metadata | Limited fields | Often no transcript |
| Third-party transcript providers | Fast | Cost, ToS, fragility |
| User-provided paste of caption + link | Always legal | Worse UX |

**V4 Phase A recommendation:** support link + optional user-pasted caption/transcript fallback; use best-effort public metadata; never claim audio understanding without a transcript.

### 3.3 APIs

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/v1/intake/reel` | `{ url, caption_override? }` → job id or discovery |
| GET | `/api/v1/intake/jobs/{id}` | Status for async extract/explain |

Prefer async job if extraction is slow.

## 4. Phase A — User-generated posts (“share news”)

### 4.1 Functional requirements

Authenticated users create a post:

- `title` (optional if URL provided)
- `url` (optional if text-only tip — discouraged)
- `commentary` (user note, max length)
- `category` hint optional

Pipeline:

1. If URL known discovery → attach commentary as `user_share` annotation (do not duplicate card)
2. Else create `RawItem` with `source_type=user_post` → explain → discovery
3. Public feed inclusion requires moderation state `approved` (or auto-approve trusted users later)

### 4.2 Social feed rules (keep Radar identity)

- Not a general social network
- No nested comment threads in V4 (optional reactions only)
- No public follower graph in V4
- Ranking still prefers signal: source tier for user_post starts low unless corroborated

### 4.3 APIs

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/v1/posts` | Create share |
| GET | `/api/v1/posts/mine` | Author’s submissions |
| POST | `/api/v1/posts/{id}/report` | Report |
| POST | `/api/v1/moderation/posts/{id}/approve` | Moderator |
| POST | `/api/v1/moderation/posts/{id}/hide` | Moderator |

## 5. Phase B — Branded Instagram account inbound

### 5.1 Concept

Operate `@ai_knowledge_radar` (name TBD). When users share reels **to** that account (DM or share flow supported by Meta):

1. Webhook / polling receives media
2. System creates discovery with:
   - `intake_channel = instagram_inbound`
   - UI badge: **Shared from reel**
   - Optional: sharer’s IG handle if available / linked user account
3. Customize feed ranking: inbound shares can appear in a “Community reels” rail or mixed feed with cap

### 5.2 Requirements

- Meta Business / Instagram Graph API app review
- Webhook signature verification
- Mapping IG users ↔ Radar users (optional link account)
- Rate limits + spam controls (same reel shared 50 times → one discovery + share counter)

### 5.3 Legal / ops checklist

- [ ] Privacy policy updated for IG data
- [ ] Data deletion callback for Meta
- [ ] Content rights: store minimal metadata; link out to Instagram
- [ ] Human moderation SLA for inbound

## 6. Data model

```text
intake_jobs
  id, type (reel_paste|user_post|ig_inbound), status, payload, error, user_id, timestamps

raw_items (extensions)
  source_type += instagram_reel | user_post
  media_metadata (caption, author_handle, thumbnail_url, transcript?)
  submitted_by_user_id?

discoveries (extensions)
  intake_channel, attribution_label, share_count, moderation_state

posts / user_shares
  id, user_id, discovery_id?, url, commentary, moderation_state, report_count

moderation_events
  id, actor_id, target_type, target_id, action, reason, created_at
```

## 7. UI / UX

- Feed card badges: `Instagram` / `Community` / `Shared from reel`
- Composer sheet: paste link OR share URL
- “My submissions” list with status (processing / pending / approved / rejected)
- Moderator console (simple table is enough)

## 8. Dependencies

| Dependency | Phase |
|---|---|
| URL allowlist + httpx fetch | A |
| Optional transcript vendor | A |
| Meta Instagram Graph API + webhooks | B |
| Object storage (thumbnails) optional | A/B |
| Moderation UI | A |

## 9. Implementation notes

New ports:

- `ReelExtractor.extract(url) -> MediaExtract`
- `ModerationService.approve/hide`
- Reuse `LlmClient.explain` and `RunIngest` patterns — prefer `ExplainSubmission` use case rather than overloading collectors

Do **not** scrape Instagram HTML in production without an ADR + legal sign-off.

## 10. Test plan

- URL validation rejects non-allowlisted hosts
- Duplicate reel URL collapses to one discovery + increments share_count
- User cannot approve their own pending post
- Moderator hide removes item from public feed but keeps audit row
- Webhook signature failure → 401 (Phase B)

## 11. Exit criteria

### Phase A

- [ ] Paste reel/link flow produces grounded discovery with uncertainty if no transcript
- [ ] User posts require auth; public visibility gated by moderation
- [ ] Attribution visible on cards
- [ ] Report + hide path works

### Phase B

- [ ] Inbound IG share creates **Shared from reel** item
- [ ] Meta data-deletion + privacy requirements documented and implemented
- [ ] Spam collapse works (N shares → 1 card)

## 12. Out of scope

- TikTok/YouTube Shorts (follow-up, same port)
- Full comments / DMs inside Radar
- Paying creators / ads

## 13. Open questions

- Personal library vs public feed default for pasted reels?
- Auto-approve users above trust score?
- Exact IG share mechanism (DM vs collaborative collection vs mention)?
