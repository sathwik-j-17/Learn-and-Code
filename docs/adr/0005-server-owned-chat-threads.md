# ADR 0005 — Chat transcripts are server-owned

## Status

Accepted — 2026-12-27

## Context

Chat used to send the whole transcript from the browser and keep history in `sessionStorage`. Closing the tab lost the conversation, and a caller could invent assistant turns. Slice 1 already requires a signed-in user for chat. A later redesign replaced per-message rows with one document per turn, a Chats page, and a token-budgeted prompt.

## Decision

The server owns each conversation.

- Threads live in Mongo (`chat_threads`). Each completed question and answer is one `chat_turns` document, keyed by `user_id`.
- Unique `(thread_id, seq)` keeps order. Unique `(thread_id, client_id)` makes a retried send return the saved turn.
- Raw turns are the record. A running `summary` on the thread is a rebuildable cache for the model.
- The Ask panel and the Chats page send only the new question: `{ "content": "...", "client_id": "..." }` to `POST /api/v1/chat/threads/{id}/messages`.
- The model sees freshly rebuilt grounding, the running summary, leftover unsummarised questions, and recent turns within a token budget. Past `[n]` citations are stripped. Unsafe turns stay visible to the user and stay out of the prompt.
- Post chat is one thread per `(user_id, item_id)`, created on the first question. Library chat keeps many threads; New chat starts another.
- A wrong owner or unknown thread id returns `404`.
- Turns are stored only after a successful generation, including a safety refusal. A 502 or 503 leaves the thread unchanged.

Legacy `POST /api/v1/chat` and `POST /api/v1/items/{id}/chat` remain as wrappers: they ignore client history and append the last user question to the matching thread.

The old `chat_messages` collection is left untouched. Local test chats from that schema do not migrate.

## Consequences

- History survives reload and another device for the same account.
- Chat is per-user memory. The assistant still has no tools, no browsing, and retrieves only public radar items.
- Long threads spend one extra LLM call at most every four turns to refresh the summary. Short chats cost nothing extra.
- `sessionStorage` chat keys are ignored and are not merged into Mongo.
