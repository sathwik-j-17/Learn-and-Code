# Slice 4 — Thumbs up / down

**Status:** `done`  
**Depends on:** [Slice 1 — mandatory login](./now-01-mandatory-login.md)  
**Next:** [Slice 5 — ask this paper](./now-05-ask-paper.md)  
**Plan index:** [now-implementation-plan.md](./now-implementation-plan.md)

## 1. Problem & goals

The feed rank is the same transparent score for every signed-in user. A user cannot tell the radar “more like this” or “less like this.”

This slice adds optional private thumbs:

- Thumbs up or down on an item
- Clicking the same thumb again clears it
- The current user’s feed order gets a small, documented nudge
- No public like counts, no black-box recommender

## 2. User stories

- As a signed-in user, I thumbs-up an item I found useful.
- As a signed-in user, I thumbs-down an item I do not want pushed at me.
- As a signed-in user, my later feed slightly prefers items I liked and slightly lowers items I disliked.
- As a signed-in user, my thumbs do not change anyone else’s feed.

## 3. Functional requirements

- Feedback value is `1` (up), `-1` (down), or cleared (`0` / absent).
- Setting the opposite value replaces the previous one.
- Clicking the active value clears feedback.
- Feedback is per `(user_id, item_id)`.
- Ranking applies **only** when building that user’s feed (and Saved can ignore the nudge).
- Search ranking stays the current relevance order in this slice. Do not mix thumbs into search unless it is trivial; feed is the requirement.
- The formula stays transparent and lives next to the existing ranker comments.

### Ranking formula

Current composite score stays `base` in `[0, 1]` from `CompositeRanker.score`.

```text
feedback_boost =  0.08   if thumbs up
feedback_boost = -0.12   if thumbs down
feedback_boost =  0.00   if no vote

final = clamp(base * (1 + feedback_boost), 0, 1)
```

Why these numbers: large enough to move a near-tie, small enough that a stale thumbs-up cannot bury a much fresher high-tier item. Diversity / per-source caps still run on the re-ranked list.

The formula lives in `personal_score` and `PersonalRanker` in `backend/app/adapters/ranking/composite.py`. `ListFeed` uses it for the signed-in reader.

## 4. Non-functional

- Routes require login
- Mutating routes use the Origin check
- Unique index on `(user_id, item_id)`
- Feed stays finite; thumbs do not add items the global ranker did not already consider, except we still rank the same candidate pool as today and only change order

Implementation note: `ListFeed` currently ranks a recent pool then applies caps. Apply `feedback_boost` after `base` is computed and before the final sort/caps.

## 5. Data model

```text
item_feedback
  id
  user_id
  item_id
  value            # 1 | -1
  updated_at
```

Indexes:

- unique `(user_id, item_id)`, which also serves lookups by `user_id`

Cleared vote = delete the document.

## 6. API

| Method | Path | Purpose |
|---|---|---|
| PUT | `/api/v1/me/items/{item_id}/feedback` | Body `{ "value": 1 }` or `{ "value": -1 }` |
| DELETE | `/api/v1/me/items/{item_id}/feedback` | Clear vote. Always `{ "ok": true }` |
| GET | `/api/v1/feed` | Include `feedback: 1 \| -1 \| 0` for the current user |

Unknown item on PUT → 404. Invalid value → 422.

Item detail, local search, web search, and Saved also return `feedback`, so every card matches.

## 7. UI / UX

- Thumbs up / down on the card and detail
- Active state visible
- No counts
- After a vote, do not reshuffle the current page under the user’s finger. Apply the new order on the next feed reload.

## 8. Implementation notes

| Concern | Location |
|---|---|
| Persistence | `FeedbackRepository` in `adapters/persistence/personal.py` |
| Use cases | `application/feedback.py` |
| Rank nudge | `ListFeed` wraps `CompositeRanker` in `PersonalRanker` |
| HTTP | `api/v1/me.py` |
| Frontend | `ItemActions` and `useItemActions` on card + detail |

Unit-test the math with a fixture item: same base, up ranks above none, down ranks below none, clamp stays in `[0, 1]`.

## 9. Test plan

- User A’s thumbs-down does not change user B’s feed order
- PUT up then PUT down replaces the value
- DELETE clears
- Ranker unit test for the three boosts
- Unauthenticated → 401
- Frontend toggles call PUT/DELETE

## 10. Exit criteria

- [x] Signed-in user can set, switch, and clear thumbs
- [x] Votes are private
- [x] That user’s next feed load uses the documented nudge
- [x] Formula is written in code comments and this POA
- [x] Per-source caps still apply

## 11. Out of scope

- Topic prefs / topic boost (not selected)
- Collaborative filtering
- Public scores
- Using thumbs as training data for an ML ranker

## 12. Open questions

None. Boost constants can be tuned later without changing the API.
