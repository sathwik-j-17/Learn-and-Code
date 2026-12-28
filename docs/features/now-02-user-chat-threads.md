# Slice 2 — Per-user chat threads, history, and context

**Status:** `done`  
**Depends on:** [Slice 1 — mandatory login](./now-01-mandatory-login.md)  
**Next:** [Slice 3 — bookmarks](./now-03-bookmarks.md)  
**Plan index:** [now-implementation-plan.md](./now-implementation-plan.md)

## 1. Problem & goals

Chat works today, but:

- The client sends the whole transcript on every request
- History lives in `sessionStorage` for the life of the tab
- Closing the tab or switching devices loses the conversation
- A caller can invent assistant turns in the request body

This slice makes chat a per-user, server-owned conversation:

- History survives refresh, new tab, and another device
- The server loads context from Mongo
- The model still sees only a short window plus fresh grounding
- One user cannot read another user’s threads

Ask-paper and ask-concept (slices 5–6) will create threads in this same store.

## 2. User stories

- As a signed-in user, I ask about a post, close the tab, and later see the same conversation.
- As a signed-in user, I open Ask AI, start a library chat, and find it again in history.
- As a signed-in user, I can start a new library chat without losing the previous one.
- As a signed-in user, opening the same post on another device continues that post’s thread.
- As a user, I cannot open someone else’s thread by guessing an id.

## 3. Functional requirements

### 3.1 Thread modes

| Mode | When | Identity |
|---|---|---|
| `library` | Ask AI with no post, or “All posts” | Many threads per user. A thread is written on the first question. |
| `post` | Ask about the opened item | **One** thread per `(user_id, item_id)` |
| `paper` | Slice 5 | One thread per `(user_id, item_id)` after the paper is stored as an item |
| `concept` | Slice 6 | One thread per ask; follow-ups stay on that thread |

This slice implements `library` and `post`. Leave `paper` and `concept` as allowed enum values so slices 5–6 do not need a migration.

### 3.2 Server owns the transcript

The product UI sends **only the new user question**.

```json
{ "content": "What is new here?" }
```

The server:

1. Authenticates the user
2. Loads the thread and checks `user_id`
3. Loads prior messages for that thread
4. Builds model history from those messages (see §3.4)
5. Runs the existing `ChatWithItem` or `StudyChat` engine
6. Persists the user turn and the assistant turn
7. Returns the assistant reply, sources, follow-ups, and thread id

The client must not send prior messages for generation. If a legacy `messages[]` body is still accepted during a short transition, ignore client history and use the database.

### 3.3 What we store

Store the dialogue and the citation chips the UI needs to redraw a turn.

Do **not** store:

- Article or PDF full text
- Retrieved chunks
- System / policy prompts
- Access tokens, password hashes, or emails inside message documents

Grounding is rebuilt every turn from the item or the library. History is conversation only.

### 3.4 Context the model sees

Keep the current engines in `backend/app/application/chat.py`. Change only where history comes from.

| Piece | Source | Cap (keep current values unless noted) |
|---|---|---|
| Safety pre-filter + Prompt Guard | Latest user question | Unchanged |
| Post grounding | Item extract / full text, chunked against the **latest** question | ~10_000 chars, top chunks as today |
| Library grounding | Retrieve from the latest question, plus the previous question only when the new one looks like a follow-up | `study_chat_pool_size` / `study_chat_top_k` |
| Dialogue | Summary + leftover questions + recent turns on **this thread** | Token budget (~1,500 recent tokens), always the last 2 turns |
| New question | Request `content` | 1–2000 chars |

Rules:

- Stored history keeps every turn so the UI can show the conversation.
- The LLM prompt uses a running summary, leftover unsummarised questions, and recent turns within a token budget. Past `[n]` citations are stripped.
- Follow-up chips come from the latest assistant turn, same as today.
- Post chat still injects the article as the primary source every turn. Do not paste the article into `chat_turns`.
- Library chat still retrieves public radar items only. Do not retrieve another user’s bookmarks or chats.
- Library search adds the previous question only when the new one looks like a follow-up.

A background summary job runs after a reply in long threads, at most once per 4 turns. Short chats cost nothing extra. The summary is a cache; raw turns stay the record.

### 3.5 Persistence timing

Persist both turns only after a successful generation (including a safety refusal, which is still a completed assistant reply).

If the LLM fails (502) or the budget is exhausted (503):

- Do not insert a half conversation
- Return the error
- The UI keeps the draft so the user can retry

### 3.6 Isolation

- Every thread/message read and write filters `user_id`
- Wrong owner or unknown id → `404` (do not reveal that the id exists)
- Message documents also store `user_id` so a bad query cannot join across users by `thread_id` alone

### 3.7 History UI

- `/chats` lists Pinned / Today / Yesterday / Previous 7 days / Older, with search, rename, pin and delete
- Open a thread → load turns from the server
- Post scope: look up the single post thread for that item; create it on the first question
- Library scope: open the latest library thread, or create one on first ask
- Ask panel: New chat, the 5 most recent chats, and Open in Chats
- Phone: list first, then the conversation full screen with a back button

## 4. Non-functional

- Same safety layers as [docs/safety.md](../safety.md)
- Chat is now per-user memory. Keep the existing rule: no tools, no browsing, retrieve only public radar items
- Per-user + per-IP chat rate limits from slice 1 still apply
- Global daily LLM token cap still applies
- Thread list must be cheap: do not load every message to render history

## 5. Data model

### `chat_threads`

```text
id
user_id
mode                  # library | post | paper | concept
item_id               # set for post / paper; empty otherwise
item_title            # post title for the history label
concept               # set for concept; empty otherwise
title                 # first user question, trimmed to ~80 chars, or a later rename
pinned
last_seq
summary               # rebuildable model cache; raw turns stay the record
summary_through_seq
created_at
updated_at
message_count
```

Indexes:

- `(user_id, pinned desc, updated_at desc)` — history list
- unique `(user_id, mode, item_id)` **only when** `mode` is `post` or `paper` and `item_id` is set  
  Implement as a partial unique index, or enforce in the application with a find-or-create.

### `chat_turns`

```text
id
thread_id
user_id
seq
client_id
question
answer
sources[]             # { n, item_id, title, url, source_name }
follow_ups[]
scope                 # in | out | unsafe
model
input_tokens
output_tokens
created_at
```

Indexes:

- unique `(thread_id, seq)`
- unique `(thread_id, client_id)`
- `(user_id, thread_id, seq)`
- text `(user_id, question, answer)` scoped to the owner

Register both documents in `backend/app/core/database.py`. Add in-memory fakes for tests, same pattern as users.

## 6. API

All routes require `CurrentUser`. Mutating routes use the Origin check from slice 1.

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/v1/chat/threads` | List my threads. Query: `mode`, `item_id`, `q`, `cursor`, `limit`. Hides empty threads. |
| POST | `/api/v1/chat/threads` | Create `{ "mode": "library" }` or `{ "mode": "post", "item_id": "..." }` |
| GET | `/api/v1/chat/threads/{id}` | Latest 30 turns. `before` loads older ones. |
| PATCH | `/api/v1/chat/threads/{id}` | Rename or pin |
| POST | `/api/v1/chat/threads/{id}/messages` | `{ "content": "...", "client_id": "..." }` → generate, persist, return reply |
| DELETE | `/api/v1/chat/threads/{id}` | Delete my thread and its turns |
| DELETE | `/api/v1/chat/threads` | Clear all of my chat history |

### Create thread

- `library`: always insert a new thread
- `post`: if this user already has a thread for that `item_id`, return it; else create. Unknown item → 404

### Send message response

Reuse the current `ChatResponse` fields and add:

```text
thread_id
```

`item_id`, `reply`, `follow_ups`, `sources`, `scope`, `mode` stay.

### Legacy endpoints

`POST /api/v1/chat` and `POST /api/v1/items/{id}/chat` may remain for one slice as thin wrappers that find-or-create the matching thread and append `messages[-1].content`. The UI must move to thread routes in this slice. After the UI is migrated, wrappers can stay for tests or be removed in a follow-up.

## 7. UI / UX

- `/chats` is the history page: New chat, search, grouped threads, rename, pin, delete
- Ask panel: New chat, the 5 most recent chats, and Open in Chats
- Shared `ChatPane` groups each question with its answer, collapses sources, and can load earlier turns

Behaviour:

- First library question with no thread: create thread, then send
- Opening a post’s Ask tab: look up that post thread; create it on the first question
- Follow-up chips still send a new question on the same thread
- Failed send restores the draft
- `sessionStorage` chat keys can be ignored after this slice; do not merge old tab history into Mongo

## 8. Implementation notes

### Backend

Suggested files (match existing layers):

| Concern | Location |
|---|---|
| Entities | `backend/app/domain/chat.py` (thread + turn) |
| Ports | `ChatThreadRepository`, `ChatTurnRepository` in `domain/ports.py` |
| Context | `backend/app/application/chat_context.py` — token budget, citation strip, follow-up detection |
| Use cases | `backend/app/application/chat_threads.py` — list, get, create, append+generate, patch, delete |
| Persistence | Beanie documents + Mongo repos; in-memory fakes |
| HTTP | `backend/app/api/v1/chat.py` (new router) rather than growing `routes.py` further |
| Container | Wire repos + thread service |

`append+generate` builds a token-budgeted dialogue (summary, leftover questions, recent turns, new question) and passes it to `ChatWithItem.execute` / `StudyChat.execute`.

### Frontend

| File | Change |
|---|---|
| `frontend/src/api/client.ts` | Thread list/get/create/send/delete |
| `frontend/src/pages/ChatsPage.tsx` | Thread sidebar, search, rename, pin, delete |
| `frontend/src/components/ChatPane.tsx` | Load thread, send `{ content }` |
| `frontend/src/components/AskPanel.tsx` | History + new chat for library |
| Tests | Chat pane loads server history; send does not post the full transcript |

### Docs

- Update [docs/safety.md](../safety.md): chat history is per-user; isolation rules
- Update architecture chat flow
- Update code map
- ADR 0005: chat transcripts are server-owned; model context is summary + recent turns + fresh grounding

## 9. Test plan

**Isolation**

- User B `GET` / `POST` / `DELETE` on user A’s thread → 404
- List threads returns only mine

**Context**

- After many turns, the LLM fake receives a token-budgeted window; a fact from turn 1 is still available through the summary or leftover questions
- Post chat still includes article grounding (existing chat tests)
- Library follow-up “and its license?” still uses the previous user question for retrieval

**Persistence**

- Send → reload `GET` thread → same messages, sources, follow-ups
- Post mode find-or-create returns the same thread id
- LLM failure leaves message_count unchanged

**Auth**

- Unauthenticated thread routes → 401

**Frontend**

- Refresh restores messages from the API mock
- New chat starts empty
- Switching posts loads the other post’s thread

## 10. Exit criteria

- [x] Chat requires login
- [x] UI sends only the new question; server stores the transcript
- [x] History survives reload and a second browser session for the same user
- [x] Model context is summary + recent turns + fresh grounding
- [x] Post chat is one thread per user per item
- [x] Library chat supports history and new chat
- [x] Cross-user access returns 404
- [x] Safety layers still run on the latest question
- [x] `docs/safety.md` describes per-user chat memory

## 11. Out of scope

- Streaming tokens
- Streaming replies, memory shared across chats, branching, shared links, automatic deletion of old chats
- Sharing threads
- Ask-paper / ask-concept (slices 5–6)
- Indexing chat logs into search

## 12. Open questions

- Delete thread in this slice or the next UI pass? **Recommendation: include delete.**
