# V6 — Trend intelligence, personal companion & distribution

**Status:** `planned`  
**Depends on:** V2 prefs, V5 index (recommended), V3 push (optional)  
**Includes:** original overview V4 trends + V5 companion + IG inbound completion

## 1. Problem & goals

After item-level discovery works, users need:

1. **Patterns** — what is accelerating across sources
2. **Continuity** — connect today’s news to what they already follow
3. **Delivery** — briefings that come to them without doom-scrolling

## 2. User stories

- As a user, I open Trends and see “Agent harnesses” rising this week with supporting discoveries.
- As a user, I follow LangGraph / Anthropic / RAG eval and get a personalized daily briefing.
- As a user, I receive a morning email digest of 5 items matched to my topics.
- As a user, a reel shared to the Radar IG account appears in-app as **Shared from reel** (if Phase B deferred from V4).

## 3. Functional requirements

### 3.1 Trend intelligence

Inputs: discoveries over sliding windows (24h / 7d / 30d).

Outputs:

- Topic clusters (embeddings + labels)
- Momentum score (volume + distinct sources + engagement)
- Emerging topic detection (new cluster vs baseline)
- Related timelines (ordered discoveries in a cluster)
- Optional comparisons (“framework A vs B” cards) when enough evidence exists

UI:

- Trends home: top accelerating topics
- Topic detail: timeline + key discoveries + “why it matters now”

### 3.2 Personal companion

- Follow entities: topics, projects, frameworks, researchers (manual + suggested)
- Daily / weekly briefing generator reusing explain/rank signals
- Learning paths (light): ordered discovery sequences beginner → advanced for a concept
- “Connect to what you read” — related to bookmarked items

### 3.3 Distribution channels

| Channel | V6 expectation |
|---|---|
| In-app briefing | Required |
| Email digest | Required (opt-in) |
| Push | Reuse V3 |
| WhatsApp | Optional experiment; document API constraints |
| Instagram inbound | Complete Phase B if not done |

Notifications remain sparse — digest > drip of every item.

### 3.4 APIs (proposed)

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/v1/trends` | Top topics windowed |
| GET | `/api/v1/trends/{topic_id}` | Topic detail |
| GET/PUT | `/api/v1/me/following` | Follow graph |
| GET | `/api/v1/me/briefing/today` | Personalized briefing |
| POST | `/api/v1/me/digest/subscribe` | Email cadence |

## 4. Non-functional

- Trend jobs are batch (nightly / hourly), not on request-path heavy compute
- Briefing generation budgeted per user/day
- Idempotent digests (no duplicate emails)

## 5. Data model

```text
topics
  id, label, aliases[], embedding?, status

topic_snapshots
  topic_id, window_start, window_end, momentum, item_ids[]

follows
  user_id, target_type, target_id, created_at

briefings
  id, user_id, period, content_json, generated_at

digest_subscriptions
  user_id, channel, cadence, last_sent_at
```

## 6. Dependencies

- Clustering / embeddings (from V5 stack)
- Email provider
- Optional WhatsApp Business API
- Meta IG (Phase B)

## 7. Implementation notes

- Batch worker: `ComputeTrends`, `GenerateBriefings`, `SendDigests`
- Reuse chat retrieval for “why this topic is moving”
- Keep overview principle: finite briefing length (e.g. max 7 items)

## 8. Exit criteria

- [ ] Trends page shows ≥3 topics with linked discoveries for a demo week
- [ ] Following topics changes briefing composition
- [ ] Opt-in email digest sends once per cadence without duplicates
- [ ] Learning path exists for at least one seeded concept
- [ ] IG inbound badge works if Phase B in scope

## 9. Out of scope

- Financial market prediction
- Guaranteed trend accuracy
- Full social following of users

## 10. Open questions

- Topic taxonomy fixed vs open clustering?
- WhatsApp in V6.0 or experimental flag only?
