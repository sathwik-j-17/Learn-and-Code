# Search

`GET /api/v1/search?q=&limit=&kind=&source_type=&since_days=` searches the saved library. It never
calls an LLM or an external API (live results are the separate **Search the web** button).

## Pipeline

1. **Understand** (`app/domain/query.py`, rules only). Filler words ("how does ... work") are
   ignored and reported back, quoted phrases are kept whole, "latest / new" raise freshness,
   "best / top / trending" raise popularity, and words such as "papers" or "models" softly prefer
   that type. If the text is only filler, the plain words are used instead.
2. **Candidates**. The database text index (any word) plus a substring match on titles and tags,
   so "gemma" finds "MedGemma". Up to 200 candidates; the substring match is a collection scan,
   fine for a library of a few thousand posts (revisit before it grows by 10x).
3. **Rank in code** (`app/domain/relevance.py`). Each query word is weighted by how rare it is in the
   candidates, matched against title (x5), tags (x3) and text (x1) as whole word, stem, prefix or part
   of a name. Posts matching every word come before posts matching only some, and a partial match must
   cover at least 30% of the query's weight (one common word out of several is not a match). Freshness
   (30-day half-life), popularity and source tier are added with small weights.
4. **Explain**. Each result lists the words that matched and where (`matched`, `matched_in`), and the
   response has an `interpreted` block (terms, phrases, ignored words, intent). The page shows
   "Ignored common words: how, does, work", marks the words in titles and TL;DRs, and offers
   **Ask AI this question** for questions.

Filters: `kind` (comma-separated), `source_type`, `since_days`. The type chips and the time window in the
results bar use them.

## Meaning-based search (optional)

Set `GEMINI_API_KEY` (free tier) and search also finds posts by meaning ("embedding store" for
"vector database"). Without a key, or with `EMBEDDINGS_ENABLED=false`, nothing changes.

- **Vectors**: after each ingest run, up to `EMBED_MAX_PER_RUN` (200) items without a vector are embedded,
  newest first, with `gemini-embedding-001` at `EMBEDDING_DIMENSIONS` (256) and normalised. They live in
  their own collection (`item_embeddings`), so reading the feed never loads them (about 1 KB per item).
  The backlog fills in over a few runs. Embedding never fails an ingest run.
- **Query**: the search text is embedded once (cached) with the retrieval-query task type.
- **Nearest**: the newest `SEMANTIC_INDEX_SIZE` (3000) vectors are held in memory as float32 and compared
  by cosine similarity, reloaded every 10 minutes and after new vectors arrive. This was chosen over an
  Atlas Vector Search index because Atlas M0 has only 3 search indexes, and the app would then need
  index management; revisit past roughly 20,000 items.
- **Fusion**: the keyword order and the meaning order are merged by reciprocal rank fusion (meaning counts
  0.8x). At most 8 results can come from meaning alone, labelled "Related by meaning"; results found by
  both are marked in the API (`match_via`).
- **Free-tier safety**: `EMBED_DAILY_CAP` (800 texts per UTC day, items and searches together, in memory)
  stops calls before the quota; `SEMANTIC_MIN_SIMILARITY` (0.6) drops weak neighbours. Any error, timeout or
  cap falls back to keyword results. The key is sent in a header and is never logged.
- **Privacy**: Google's pricing page says free-tier content may be used to improve its products. Only public
  post text and the reader's search text are sent.


## Sources

**Collected hourly** (searched locally, no live call): Hugging Face daily papers, HF blog, OpenAI,
Google DeepMind, Google Research, Engineering at Meta, NVIDIA Technical Blog, Microsoft Research, AWS
Machine Learning Blog, Berkeley AI Research (BAIR), Simon Willison's Weblog, arXiv, Hacker News, GitHub,
and trending HF models, datasets and Spaces. Mixed-topic feeds (NVIDIA, Microsoft Research, Simon
Willison, Google Research, Meta) keep only AI-relevant posts. Turn any off with `ENABLED_SOURCES`.

**"Search the web"** (only when the reader presses the button) sends each source its own short keyword
query, not the whole sentence (filler words and type words like "papers" are dropped, at most 5 words):

| Source | Query |
| --- | --- |
| Hugging Face papers | keywords, relevance order (tried before arXiv) |
| Hugging Face models / datasets | keywords; models by trend score, or newest for "latest" |
| arXiv | `all:a AND all:b`; submission date order for "latest" |
| Hacker News | keywords, stories with 20+ points; by date for "latest" |
| GitHub | keywords in name, description, topics; pushed in the last year; stars, or updated for "latest" |
| Tavily (optional) | the typed question, basic depth |

Results are stored with `origin = "web"`: they are found by later searches and labelled "From web
search", but never enter the home feed or the library chat pool. If scheduled collection later finds the
same item it joins the feed.

### Optional free-tier extras (off until a key is set)

- **Tavily** (`TAVILY_API_KEY`): a fifth source behind the button. The free plan is 1,000 credits a
  month and a basic search is 1 credit. `TAVILY_MONTHLY_CAP` (800) is counted in the ledger *before* each
  call, per UTC month, and the page shows "used of cap". At the cap the source reports a used-up
  allowance and the rest of the search carries on. Auto parameters are off because they can switch to the
  2-credit depth. Create the account and key yourself at tavily.com.
- **Semantic Scholar** (`SEMANTIC_SCHOLAR_API_KEY`): a "Related papers" list on paper cards, from the
  Recommendations API (`/papers/forpaper/arXiv:<id>`), cached 24 hours per paper, paced to 1 call a
  second, capped at `SEMANTIC_SCHOLAR_DAILY_CAP` (500) a day. Without a key the keyless shared pool
  answers 429 too often to rely on, so the box stays hidden. Free keys come from Semantic Scholar's
  request form.
- The counters live in the existing `llm_daily_usage` collection under keys such as `tavily:2026-12`
  (it expires rows after 40 days).
