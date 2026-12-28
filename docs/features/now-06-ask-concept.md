# Slice 6 — Ask this concept

**Status:** `done` ([ADR 0007](../adr/0007-ask-paper-and-concept.md))  
**Depends on:** [Slice 1](./now-01-mandatory-login.md), [Slice 2](./now-02-user-chat-threads.md)  
**Plan index:** [now-implementation-plan.md](./now-implementation-plan.md)

## 1. Problem & goals

Library chat can already answer “What is MCP?” if the user phrases it as a chat question. There is no dedicated concept action that returns a short definition plus related radar items and then keeps that conversation.

This slice adds:

- User types a concept (`MCP`, `LoRA`, `KV cache`)
- System retrieves related stored items (keyword search, plus meaning search when embeddings are on)
- One grounded answer: short definition, cite radar items, say clearly when the library is thin
- Save a `concept` thread so follow-ups continue

This reuses study chat + search. It does not need a new vector database.

## 2. User stories

- As a signed-in user, I ask “MCP” and get a short definition plus related feed items I can open.
- As a signed-in user, if the radar has little on that concept, the answer says so and labels general knowledge.
- As a signed-in user, I can ask a follow-up on the same concept thread later.

## 3. Functional requirements

### 3.1 Input

- `concept`: trimmed string, length 2–80
- Reject empty / too long with 422

### 3.2 Retrieval

1. Run existing local search for the concept (`LocalSearch`), limit ~8
2. If semantic search is enabled, fusion already happens inside search — reuse that path rather than a second index
3. Related items in the response are those search hits (id, title, url, source, snippet)

### 3.3 Answer

Build a concept prompt (new prompt file, for example `prompts/concept/v1`) that asks for:

- 1 short definition paragraph
- Why a builder might care
- Citations to the numbered related items when they support a claim
- Explicit “The radar has little stored on this” when retrieval is empty or weak
- The same `<scope>` / safety policy as study chat

Run the existing safety gate on the concept string.

Do not invent papers or benchmark numbers.

### 3.4 Thread

- Create a `concept` thread titled with the concept
- Store the first user message as the concept text
- Store the assistant definition with sources
- Follow-ups go through `POST /api/v1/chat/threads/{id}/messages` and use study-chat / concept context: keep retrieving with the concept plus the latest question

### 3.5 Cache

Optional in this slice: cache the first definition per normalized concept for a short TTL to save tokens. If skipped, every ask generates. Prefer skip unless the daily cap is already tight. If added, key by normalized concept + prompt version, and still create a **per-user** thread (do not share threads).

## 4. Non-functional

- Login required
- Rate-limit like chat
- Global LLM cap applies
- Related items are public radar items only

## 5. Data model

No new collection. Use:

- `raw_items` via search
- `chat_threads` with `mode=concept` and `concept` filled
- `chat_turns` for the definition and follow-ups

## 6. API

| Method | Path | Auth | Purpose |
|---|---|---|---|
| POST | `/api/v1/ask/concept` | user | `{ "concept": "MCP" }` |

Response:

```text
concept
definition          # assistant text
sources[]           # cited radar items
related[]           # search hits as FeedItemOut for the UI list (may overlap sources)
thread_id
scope
```

Follow-ups use the thread message API from slice 2.

Definitions are not cached. Web-search items (`origin="web"`) are left out of retrieval. Retrieval counts as weak when there are no hits or no hit matched the concept's own words. An unsafe concept returns the chat refusal on a caller-owned thread with `scope=unsafe` and no related items.

## 7. UI / UX

- Omnibox: if the query looks like a short concept (few tokens, no arXiv id), offer **Ask this concept** next to search
- Result panel: definition, source chips, related item list
- “Continue in chat” opens Ask AI on that `thread_id`
- Related item click opens the normal detail pane

## 8. Implementation notes

| Concern | Location |
|---|---|
| Use case | `backend/app/application/ask_concept.py` |
| Prompt | `backend/app/prompts/concept/v1.md` |
| Retrieval | reuse `LocalSearch` |
| Safety / finish_answer | reuse `application/chat.py` helpers |
| HTTP | `api/v1/ask.py` (same router as ask-paper) |
| UI | `Omnibox`, `ConceptPanel`, `AskPanel` |

Keep orchestration in `application/`, not in the route.

## 9. Test plan

- Known concept with fixture items returns related hits and a mock definition
- Empty library still returns a labelled general-knowledge style mock answer, not a crash
- Unsafe concept string is refused by the safety gate
- Unauthenticated → 401
- Returned `thread_id` belongs to the caller; follow-up appends to that thread
- User B cannot open user A’s concept thread

## 10. Exit criteria

- [x] Signed-in user can ask a concept and get a definition plus related items
- [x] Thin retrieval is stated, not fabricated as radar coverage
- [x] Conversation continues on a saved concept thread
- [x] Safety layers run
- [x] No new vector store

## 11. Out of scope

- Concept encyclopedia pages
- Learning paths (V6)
- Caching unless needed for cost
- Cross-user concept analytics

## 12. Open questions

None for this slice.
