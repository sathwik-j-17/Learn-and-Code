# Slice 5 — Ask this paper

**Status:** `done` ([ADR 0007](../adr/0007-ask-paper-and-concept.md))  
**Depends on:** [Slice 1](./now-01-mandatory-login.md), [Slice 2](./now-02-user-chat-threads.md)  
**Next:** [Slice 6 — ask this concept](./now-06-ask-concept.md)  
**Plan index:** [now-implementation-plan.md](./now-implementation-plan.md)

## 1. Problem & goals

Paper cards already exist when arXiv / HF Daily Papers collected them. A user cannot paste an arbitrary arXiv id or URL and get a grounded brief.

This slice adds:

- Paste `1706.03762`, `arXiv:1706.03762`, or an `arxiv.org/abs|pdf` URL
- Resolve or fetch the paper
- Store it as a normal raw item if it is new
- Generate the existing on-open summary
- Open the paper and a `paper`/`post` chat thread for follow-ups

PDF upload and full-section parse stay later. The brief uses the abstract (and any text the existing article fetcher can already get). If the extract is thin, the summary keeps its uncertainty notes.

## 2. User stories

- As a signed-in user, I paste an arXiv URL and get the same card + summary I would get from the feed.
- As a signed-in user, if the radar already stored that paper, I open the existing item instead of a duplicate.
- As a signed-in user, I can ask follow-up questions; they land on my saved thread for that paper.
- As a signed-in user, a bad id returns a clear error, not a fake summary.

## 3. Functional requirements

### 3.1 Input

Accept one string `query`:

- `1706.03762` or `1706.03762v2` (strip version)
- `arXiv:1706.03762`
- `https://arxiv.org/abs/1706.03762`
- `https://arxiv.org/pdf/1706.03762.pdf`
- `https://export.arxiv.org/abs/1706.03762`

Reject other hosts and non-ids with 422.

Reuse / extend `arxiv_id_of` in `backend/app/application/related.py`. Today it only reads ids from stored paper records. Add `parse_arxiv_query(text) -> str | None` for pasted input.

### 3.2 Resolve

1. Normalize to the base arXiv id (no version suffix)
2. Look up an existing raw item by `extra.arxiv_id`, `external_id`, or canonical abs URL
3. If found, use that item
4. If missing, fetch from the arXiv API by `id_list` (respect the shared 3-second `ARXIV_GATE`)
5. If arXiv returns no entry, 404
6. Store with the existing ingest/dedupe path (`store_item` / content hash + canonical URL)
7. Run existing `SummarizeItem` (cache hit if already summarized)
8. Find-or-create the user’s chat thread for that item (`mode=paper` or `mode=post`; pick **`paper`** so history can label it, but grounding is the same item text)

### 3.3 Response

Return enough for the UI to open the item:

```text
item          # FeedItemOut
summary       # DiscoveryOut
thread_id
created       # true if this request stored a new raw item
cached        # true if the summary came from the cache
```

### 3.4 Cost and limits

- Fetching arXiv metadata is cheap; summarizing spends LLM tokens on first open, same as any item
- Require login
- Rate-limit ask-paper like summarize (per user + IP)
- Honour the global daily LLM cap
- Do not start a second summary if one is already cached

## 4. Non-functional

- Never invent benchmark numbers; existing summarize prompt rules apply
- arXiv fetch uses the same HTTP stack and User-Agent as collectors
- SSRF: only the arXiv API URL built from a validated id, never a user-supplied fetch URL beyond parsing the id out of an arxiv.org link

## 5. Data model

No new collection required.

- New papers become `raw_items` with `source_type=arxiv`, `extra.arxiv_id`, `extra.pdf_url`
- Summaries land in the existing discovery cache
- Follow-ups use `chat_threads` / `chat_turns` from slice 2

## 6. API

| Method | Path | Auth | Purpose |
|---|---|---|---|
| POST | `/api/v1/ask/paper` | user | `{ "query": "https://arxiv.org/abs/1706.03762" }` |

Errors:

| Status | When |
|---|---|
| 401 | Signed out |
| 422 | Not an arXiv id / URL |
| 404 | Valid id, arXiv has no such paper |
| 429 | Rate limited |
| 502 / 503 | Summary generation failed or budget exhausted (item may still have been stored) |

If summarize fails after store, the error detail is `{ "message": "...", "item_id": "..." }` so the UI opens the raw card and retries summarize. If arXiv itself cannot be reached, the response is a plain `502`.

## 7. UI / UX

- Ask AI or omnibox: if the text looks like an arXiv id/URL, offer **Ask this paper**
- Dedicated small field is acceptable: “Paste an arXiv id or URL”
- On success, open the item detail (summary tab) and attach the returned `thread_id`
- Show a loading state: “Fetching paper…” then the normal summary spinner

## 8. Implementation notes

| Concern | Location |
|---|---|
| Parse id | `application/related.py` or `domain/query.py` |
| Fetch by id | new helper next to `ArxivCollector.parse` — `id_list=` query, reuse `parse()` |
| Store | existing ingest store/dedupe |
| Summarize | existing `SummarizeItem` |
| Thread | slice 2 find-or-create |
| HTTP | `api/v1/ask.py` |
| UI | `Omnibox` / `AskPanel` / `HomePage` |

Do not scrape the PDF in this slice. Do not add `pymupdf`.

Tests should mock arXiv HTTP with a fixture Atom entry, same style as collector tests.

## 9. Test plan

- Parse table: bare id, versioned id, abs URL, pdf URL, garbage
- Existing item is reused (no second raw item)
- Unknown valid-looking id with empty arXiv response → 404
- Non-arXiv URL → 422
- Unauthenticated → 401
- Repeat ask hits summary cache (`cached=true`)
- Thread id returned and owned by the caller

## 10. Exit criteria

- [x] Signed-in user can paste a known arXiv id/URL and get item + grounded summary
- [x] Duplicate paste opens the same item
- [x] Follow-up chat uses the saved thread
- [x] Invalid input and missing papers fail cleanly
- [x] No PDF upload, no new vector stack

## 11. Out of scope

- PDF upload
- Full paper section parse
- Papers with Code enrichment
- Non-arXiv paper hosts

## 12. Open questions

None for this slice.
