# Concept & application flows

Use this doc to understand **what the product is**, **how a user moves through it**, and **how data moves through the system**. Implementation map: [engineering/code-map.md](./engineering/code-map.md).

---

## 1. Core concept (30 seconds)

AI Knowledge Radar is not a blog and not a firehose.

It is a **pipeline + feed**:

1. Watch selected AI sources (and later: user/Instagram intake)  
2. Turn each item into a **grounded structured brief**  
3. Show a **small ranked set** of what is worth attention  
4. Let the user go deeper only on demand  

Mental model:

```text
World of AI noise  →  Radar filter  →  Finite feed  →  Deep dive / source / chat
```

---

## 2. Key objects

| Object | Meaning |
|---|---|
| **RawItem** | What we collected (title, URL, extract, hash, source) |
| **Discovery** | What we generated (summaries, category, scores) linked to a raw item |
| **Feed** | Ranked list of discoveries for the UI |
| **User** (V2+) | Identity, prefs, bookmarks |
| **Intake job** (V4+) | Async reel/post processing |
| **Chat thread** (V5+) | Conversational Q&A with citations |

Raw and Discovery stay separate so we can regenerate explanations without re-fetching forever.

---

## 3. Primary user journey (MVP → end state)

### 3.1 Daily scan (MVP+)

```mermaid
flowchart TD
  openApp[OpenApp] --> seeFeed[SeeRankedFeed]
  seeFeed --> skimCard[Skim30sSummary]
  skimCard --> decide{WorthDeeper}
  decide -->|No| nextCard[NextCard]
  decide -->|Yes| openDetail[OpenExplanation]
  openDetail --> deepDive[ReadDeepDive]
  deepDive --> openSource[OpenOriginalSource]
  nextCard --> seeFeed
```

### 3.2 Personalized day (V2+)

```mermaid
flowchart TD
  login[Login] --> feed[PersonalizedFeed]
  feed --> bookmark[BookmarkItem]
  bookmark --> saved[SavedChip]
  feed --> thumbs[ThumbsUpOrDown]
  thumbs --> nextLoad[NudgedOrderOnNextFeedLoad]
```

### 3.3 Paste a reel (V4)

```mermaid
flowchart TD
  paste[PasteReelUrl] --> validate[ValidateAllowlist]
  validate --> extract[ExtractCaptionOrTranscript]
  extract --> explain[LLMStructuredExplain]
  explain --> card[DiscoveryWithInstagramBadge]
  card --> feed[AppearsInFeedOrPending]
```

### 3.4 Ask a paper / concept (V5)

```mermaid
flowchart TD
  ask[AskPaperOrConcept] --> retrieve[RetrieveChunks]
  retrieve --> generate[LLMAnswerWithCitations]
  generate --> chips[CitationChips]
  chips --> openDiscovery[OpenDiscoveryCards]
```

### 3.5 Shared from reel — brand IG (V4B/V6)

```mermaid
flowchart TD
  userShare[UserSharesReelToBrandIG] --> webhook[MetaWebhookOrPoll]
  webhook --> ingest[CreateIntakeJob]
  ingest --> explain[ExplainAndDedupe]
  explain --> badge[FeedItemSharedFromReel]
```

---

## 4. System flow — discovery pipeline (MVP)

This is the backbone every engineer should know.

```mermaid
flowchart TD
  sched[SchedulerOrManualRun] --> collectors[SourceCollectors]
  collectors --> normalize[NormalizeCollectedItem]
  normalize --> dedupe[DedupeByCanonicalUrlOrHash]
  dedupe --> persist[SaveRawItemNoLlm]
  persist --> rank[CompositeRankerCheapSignals]
  rank --> api[FeedAPI]
  api --> ui[ReactFeedUI]
  ui --> open[OpenItem]
  open --> cache{CachedSummary}
  cache -->|hit| show[ShowExplanation]
  cache -->|miss| llm[LlmExplainOnce]
  llm --> show
  show --> chat[ChatWithThisPost]
```

The LLM is never called at ingest. It runs only when a reader opens an item (once, then cached) or chats with it (rate-limited). See [ADR 0002](./adr/0002-raw-feed-lazy-summaries.md).

### Ranking (transparent)

Minimum V1 composite:

```text
score = 0.40·freshness(24h half-life) + 0.25·source_tier
      + 0.20·engagement(log-scaled points / upvotes / trendingScore / stars)
      + 0.15·AI-relevance(keywords; 1.0 for AI-native sources)
```

Each reader's feed then applies their own thumbs before sorting and the per-source caps:

```text
final = clamp(score * (1 + feedback_boost), 0, 1)
feedback_boost = +0.08 up, -0.12 down, 0 otherwise
```

Bookmarks do not change this order. See [ADR 0006](./adr/0006-private-bookmarks-and-feedback.md).

The feed caps items per source (`FEED_MAX_PER_SOURCE`) so one busy source cannot fill it. Later: topic boost (V2), corroboration — still documented, not opaque.

### Progressive depth (content contract)

| Layer | Question answered |
|---|---|
| 30-second summary | What is it? |
| Explanation | Problem, how it works, why it matters, who should care |
| Deep dive | Trade-offs, details, practical notes |
| Source | Original paper/repo/post/reel |

---

## 5. System flow — read path (current code)

```text
Browser (signed-in session cookie)
  → GET /api/v1/feed?section=news|hub
  → ListFeed use case
  → RawItemRepository.list_recent + Ranker.rank (+ per-source cap)
  → raw cards (title, source, snippet, metrics, summary_status)

Open a card
  → POST /api/v1/items/{id}/summarize
  → SummarizeItem: cache hit → return; miss → fetch body if thin → LlmClient.explain → save
  → explanation sections

Ask a question
  → POST /api/v1/items/{id}/chat   (429 when over the per-client limit)
  → ChatWithItem: grounding context from the item text → LlmClient.chat
```

Pipeline (scheduler or ops):

```text
APScheduler every INGEST_INTERVAL_MINUTES, or POST /api/v1/pipeline/run (X-Pipeline-Token)
  → RunIngest → live collectors → dedupe → RawItemRepository (no LLM)
```

---

## 6. Target app information architecture (end state)

```text
App shell
├── Feed (default)
│   ├── Discovery card
│   └── Detail sheet / page
├── Trends (V6)
├── Chat (V5)
│   ├── Radar chat
│   ├── Ask paper
│   └── Ask concept
├── Submit (V4)
│   ├── Paste reel
│   └── Share news
├── Saved / Following (V2/V6)
└── Settings / Profile (V2)
    ├── Topics
    ├── Notifications
    └── Linked IG (optional)
```

First screen stays a **feed composition**, not a multi-widget dashboard.

---

## 7. AuthZ quick map (V2+)

| Action | Anonymous | User | Moderator | Admin |
|---|---|---|---|---|
| Read feed / search / chat | No | Yes | Yes | Yes |
| Bookmark / prefs | No | Own | Own | Own |
| Submit reel/post | No | Yes | Yes | Yes |
| Approve/hide UGC | No | No | Yes | Yes |
| Manage users/sources | No | No | Limited | Yes |

---

## 8. Scaling flow (V7 mental model)

```mermaid
flowchart LR
  client[Clients] --> api[StatelessAPIReplicas]
  api --> cache[Cache]
  api --> db[(MongoAndIndexes)]
  api --> queue[JobQueue]
  queue --> workers[Workers]
  workers --> llm[LLMProvider]
  workers --> db
```

Rule of thumb:

- **Reads** (feed/detail) stay cheap and cached  
- **Writes that call LLMs** (explain, chat, reel) go to workers with budgets  

---

## 9. Failure modes engineers should design for

| Failure | Expected behavior |
|---|---|
| One source down | Other sources still process; error logged for that source |
| LLM 429/5xx | Retry with backoff; item marked failed; no silent fake summary |
| Duplicate URL | Skip re-explain; keep single discovery |
| Reel with no transcript | Caption-only explain + strong uncertainty notes |
| Chat without evidence | Refuse to invent; say knowledge gap |
| Queue backlog | API still serves feed; lag visible to ops |

---

## 10. How to use this doc in PRs

When you add a feature, state which journey/flow it extends:

- Daily scan  
- Personalized day  
- Paste reel  
- Ask paper/concept  
- Shared from reel  
- Pipeline / read path / scale path  

If it does not fit, update [vision-end-state.md](./vision-end-state.md) or [roadmap.md](./roadmap.md) in the same PR.
