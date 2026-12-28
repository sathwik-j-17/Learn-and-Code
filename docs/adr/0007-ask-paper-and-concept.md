# ADR 0007 — Ask this paper and ask this concept

## Status

Accepted — 2026-12-28

## Context

Readers could only open papers the scheduler had collected. Slice 5 lets a signed-in reader paste an arXiv id or URL and get the same card, summary and saved conversation. Slice 6 adds a concept action that returns a short cited definition and related radar items, then keeps that conversation.

## Decision

### Ask this paper

- `POST /api/v1/ask/paper` accepts one pasted string. The server parses out a new-style base arXiv id (`1706.03762`) from a bare id, an `arXiv:` id, or an `arxiv.org` / `export.arxiv.org` abs or pdf URL. Anything else is `422`.
- The only outbound lookup is the fixed arXiv API with `id_list={validated id}`, behind the shared 3-second arXiv gate. The pasted URL is never fetched. An empty feed or an arXiv error entry is `404`.
- An existing paper is reused by `extra.arxiv_id`, `external_id`, or its arXiv or Hugging Face paper URL.
- A new paper is stored with `origin="collected"`, so it joins the shared feed and the library chat pool. A paper first stored by web search is promoted to `collected`.
- The summary is the existing shared `SummarizeItem` cache. If it fails after the paper is stored, the error detail is `{ "message": "...", "item_id": "..." }`.
- Every valid request counts against the summary rate limit, per IP and per user.

### Paper threads

- `paper` threads use the same item grounding as `post` threads.
- A reader has one conversation per item. Opening either mode reuses an existing `post` or `paper` thread for that item.
- New conversations on paper cards start as `paper`.

### Ask this concept

- `POST /api/v1/ask/concept` accepts a trimmed concept of 2–80 characters. Anything else is `422`.
- The concept passes the same input safety gate as chat. A refusal is stored on a caller-owned thread with `scope=unsafe`, and later turns on that thread stay refused.
- Retrieval is the existing `LocalSearch` with up to 8 hits, including meaning search when embeddings are on. Items stored by a reader's web search (`origin="web"`) are left out, as in the feed and library chat. The answer uses the `concept/v1` prompt with the shared policy and the usual answer checks.
- Weak retrieval means no hits, or no hit that matched the concept's own words. The definition then says "The radar has little stored on this." and labels general knowledge.
- Each ask creates a new per-user `concept` thread titled with the concept. The first turn stores the concept text and the definition with its cited sources. Definitions are not cached.
- `related[]` is the list of search hits as `FeedItemOut`. When retrieval is weak, it keeps only the hits the answer cited.
- An answer that cites nothing is labelled `General knowledge:`.
- Follow-ups use the normal thread message API. They search again with the stored concept plus the latest question and answer with the concept prompt.
- Concept threads are created only through this route. Requests count against the chat rate limit and the global daily LLM cap.

## Consequences

- One reader's pasted paper can appear in every reader's feed. Older papers rank low on freshness, so the UI adds the opened paper to the top of the reader's current list.
- There is no PDF upload and no full-text paper parsing.
- Chat responses report the thread's real mode.
- Asking the same concept twice generates two definitions and two threads.
