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
  login[Login] --> prefs[TopicPrefsLoaded]
  prefs --> feed[PersonalizedFeed]
  feed --> bookmark[BookmarkItem]
  bookmark --> saved[SavedTab]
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
  normalize --> dedupe[DedupeByUrlOrHash]
  dedupe --> extract[SourceAwareExtract]
  extract --> llm[LlmExplainStructuredJson]
  llm --> persist[SaveRawItemAndDiscovery]
  persist --> rank[CompositeRanker]
  rank --> api[FeedAPI]
  api --> ui[ReactFeedUI]
```

### Ranking (transparent)

Minimum V1 composite:

```text
score ≈ freshness + source_tier + relevance
```

Later: topic boost (V2), corroboration, engagement percentiles — still documented, not opaque.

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
Browser
  → GET /api/v1/feed
  → ListFeed use case
  → DiscoveryRepository.list_recent + Ranker.rank
  → JSON cards
  → optional GET /api/v1/discoveries/{id}
```

Pipeline seed (dev/ops):

```text
POST /api/v1/pipeline/run
  → RunIngest
  → collectors + llm + repos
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
| Read public feed | Yes | Yes | Yes | Yes |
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
