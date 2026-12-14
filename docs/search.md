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
