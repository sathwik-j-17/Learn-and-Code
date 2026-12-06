# AI Knowledge Radar — V1 Research Findings

Date: 2026-12-06  
Status: Research complete — ready for initial code setup decisions

---

## 1. What exists (closest cousins)

| Project | Type | Overlap with us | Key lesson |
|---|---|---|---|
| [rvzaku/neuralfeed](https://github.com/rvzaku/neuralfeed) | App feed (FastAPI + Next.js) | **Highest** — personal AI analyst, finite ranked feed, structured briefs | Closest product twin. On-demand summaries, unified Article schema, APScheduler, feedback → ranking |
| [abhinavmakes/watcher](https://github.com/abhinavmakes/watcher) | Story-clustered feed | High on UX idea | Cluster same event into one card; entity-anchored clustering; classify before embed |
| [reformdai/daily-hot-tracker](https://github.com/reformdai/daily-hot-tracker) | Daily digest script | High on ranking logic | Best ranking formula: engagement percentile + source tier + recency half-life + corroboration |
| [frankzch/ai-news-brief](https://github.com/frankzch/ai-news-brief) / inbrief.info | Production digest engine | High on pipeline | Source catalog, SimHash+pgvector dedup, per-content-type prompts, engagement gates |
| [YeeKal/ai-daily](https://github.com/YeeKal/ai-daily) | Push digest | Medium | GitHub README deep-dives; HN = article + comment tree; score≥90 instant push |
| [Neetx/ai-research-radar](https://github.com/Neetx/ai-research-radar) | Trend ledger (markdown agent) | Medium for V4 | Primary vs social intake lanes; trend stages — inspiration for later roadmap, not V1 |
| AlphaSignal / TLDR AI / Rundown / Ben's Bites | Commercial email | Competitive context | Market is email digests; progressive-depth **app feed** is still a gap |

**Differentiation still open:** progressive depth (30s → explanation → deep dive → source) in a scannable app feed, grounded and regenerable. Most OSS/products stop at 1–2 sentence digests or email.

---

## 2. Source feasibility (verified 2026-12-06)

| Source | Access method | Status | V1 notes |
|---|---|---|---|
| **OpenAI Blog** | Official RSS `https://openai.com/news/rss.xml` | ✅ 200, `text/xml` | Reliable first-party |
| **Anthropic** | HTML news index `https://www.anthropic.com/news` (no official RSS) | ✅ 200 | Need HTML list scraper or community feed (e.g. Olshansk `feed_anthropic_news.xml`); daily-hot-tracker uses HTML selectors |
| **Hacker News** | Algolia API `https://hn.algolia.com/api/v1/search` | ✅ JSON works | Prefer Algolia over HTML scrape. Use front_page **+** AI keyword search (last 24h) so AI stories that miss the homepage still appear |
| **GitHub Trending** | No official API; HTML `github.com/trending` or third-party mirrors | ✅ page reachable | Scrape carefully or use a maintained mirror (e.g. githubtrending.today). Prefer README fetch for summarization. Filter to AI-related via topics/keywords/LLM |
| **HF Daily Papers** (optional V1.1) | `https://huggingface.co/api/daily_papers` | ✅ 200 | Cheap research signal without full arXiv pipeline |

### Recommended V1 source set (unchanged + access clarity)

1. GitHub Trending (AI-filtered) — scrape or mirror + README excerpt  
2. OpenAI Blog — RSS  
3. Anthropic News — HTML list adapter  
4. Hacker News — Algolia front_page + AI keyword search  

**Do not start with:** X/Twitter, YouTube transcripts, 400 RSS feeds, full arXiv PDF parsing.

**First expansion candidates after V1 works:** DeepMind RSS, HF Blog RSS, HF Daily Papers, Reddit r/MachineLearning + r/LocalLLaMA (RSS often rate-limited).

---

## 3. Pipeline patterns to adopt vs skip

### Adopt for V1

```
Scheduled job
  → per-source collectors (normalize → RawItem)
  → canonical URL dedupe
  → light title/near-dup merge (optional corroboration count)
  → keyword / source-tier relevance gate
  → content extract (RSS body / README / trafilatura / HN comments)
  → LLM structured explanation (grounded in extract only)
  → store RawItem + ProcessedDiscovery separately
  → rank: recency + source weight + relevance + traction percentile
  → FastAPI feed + React discovery UI
```

| Pattern | Borrow from | Why |
|---|---|---|
| Unified item schema across sources | NeuralFeed | Consistent feed regardless of origin |
| Raw vs generated separation | Our overview + NeuralFeed cache | Regen / audit summaries |
| On-demand or cached structured brief | NeuralFeed | TL;DR · What · Why · How · Who — maps to our card |
| Source-aware extraction | NeuralFeed, ai-daily | README for GH; comments for HN; readable text for blogs |
| Transparent composite ranking | daily-hot-tracker, marcT1 dashboard | No black-box recommender in V1 |
| Engagement as **within-source percentile** | daily-hot-tracker | HN points ≠ Reddit upvotes |
| Source tiers (T1 lab > T2 media > T3 community) | daily-hot-tracker | Matches "signal over noise" |
| Keyword prefilter with word boundaries | daily-hot-tracker | Cheap LLM cost control |
| Cap feed size / diversity | daily-hot-tracker, NeuralFeed | Finite feed, not doom-scroll |
| Cost gates (skip LLM for known/noise) | Watcher | Keep MVP cheap |

### Defer (valuable, not V1)

| Pattern | Borrow from | When |
|---|---|---|
| Entity-anchored story clustering | Watcher | V1.5+ once dupes hurt UX |
| SimHash + pgvector semantic dedup | ai-news-brief | After URL+title merge is insufficient |
| Thumbs → personalization | NeuralFeed | V2 |
| LangGraph multi-agent / reflector loops | ArxivDigest, ai-news-intelligence | Overkill until paper deep-dives |
| Playwright login scraping (X/Reddit/YT) | ai-news-brief | Fragile ops; avoid early |
| Trend stage ledger | ai-research-radar | V4 |

---

## 4. Recommended ranking formula (V1)

Keep it explicit and tunable:

```
score =
  0.35 * freshness(half_life_hours=24)
+ 0.25 * source_tier_weight        # OpenAI/Anthropic high; GH medium; HN varies
+ 0.20 * llm_or_rule_relevance     # 0–1 GenAI / AI-engineering relevance
+ 0.15 * engagement_percentile     # within that source only
+ 0.05 * corroboration_bonus       # same story seen on 2+ sources (if merged)
```

Rules:
- Drop items older than ~72h (except undated chart items like GH Trending).
- Cap GitHub items in the daily top set (e.g. max 2–3) so the feed is not repo spam.
- Prefer first-party URL when merging duplicates.

---

## 5. Recommended summary schema (align with overview)

Generate only from extracted source text; if missing, say so.

```json
{
  "title": "...",
  "summary_30s": "...",
  "problem": "...",
  "how_it_works": "...",
  "why_it_matters": "...",
  "who_should_care": "...",
  "category": "Agents | RAG | Models | Research | Developer Tools | ...",
  "deep_dive": "...",
  "source_links": ["..."],
  "uncertainty_notes": "...",
  "relevance_score": 0.0,
  "model": "...",
  "prompt_version": "v1"
}
```

Prompt principles from existing systems:
- Per-type prompts later (news / discussion / opensource); one solid prompt is enough for V1.
- Validate JSON fields; retry once on invalid output.
- Never invent benchmarks, dates, or claims not in the extract.
- Rewrite slug titles (`owner/repo`) into plain English with deterministic fallback.

---

## 6. Suggested V1 tech stack (refined)

Aligned with overview + what shipping cousins use:

| Layer | Choice | Rationale |
|---|---|---|
| Backend | Python + FastAPI (async) | Matches NeuralFeed/Watcher; good for collectors + LLM |
| Frontend | React (Vite) or Next.js | Overview said React; Next.js is common in cousins — decide at setup |
| DB | MongoDB (per overview) **or** Postgres | Mongo matches overview; Postgres+pgvector eases later semantic dedup. Prefer **Mongo for V1** if we want to stick to the overview; revisit if clustering/embeddings become central |
| Scheduler | APScheduler in-process, or cron / GitHub Actions | Start simple |
| LLM | Any OpenAI-compatible API (Groq/DeepSeek/OpenAI) | Structured JSON generation |
| Extraction | feedparser + httpx + trafilatura; README via raw GitHub | Proven combo |
| Deploy | Local first; simple cloud later | Validate product before infra |

**Data entities** (confirm overview):

- `raw_items` — source metadata, URL, extract, hash, status  
- `discoveries` — generated fields, scores, model/prompt version, link to raw_item_id  

---

## 7. Product decisions locked for setup

1. **Primary UX:** ranked discovery feed with progressive depth — not email-first.  
2. **V1 sources:** GH Trending, OpenAI RSS, Anthropic HTML, HN Algolia (+ AI search).  
3. **Pipeline:** collect → normalize → URL dedupe → extract → LLM structure → store → rank → serve.  
4. **No V1:** personalization, story clustering, X/YouTube, arXiv PDFs, multi-channel notifications, multi-agent orchestration.  
5. **Quality bar:** grounded summaries + finite high-signal feed beat breadth.  
6. **Success check:** a few minutes in the app → know what’s new, why it matters, whether to go deeper.

---

## 8. Risks / gotchas learned from others

- **Anthropic has no reliable official RSS** — plan an HTML adapter from day one.  
- **GitHub Trending third-party APIs die** — don’t hard-depend on one mirror; own a scraper with tests.  
- **Reddit JSON often 403; RSS often 429** — fine to skip Reddit in V1.  
- **Title-only SimHash is weak** — URL + title similarity first; embeddings later.  
- **Same story, many outlets** — without merge, the feed feels spammy (Watcher’s core insight).  
- **LLM cost** — classify/filter cheaply before long deep-dives; cache summaries.  
- **Hallucination** — always pass extract text; surface uncertainty; keep original link prominent.

---

## 9. Repos to keep open while building

1. NeuralFeed — architecture, API shape, summary UX  
2. daily-hot-tracker — ranking, merge, source tiers, HN Algolia  
3. Watcher — clustering inspiration (later), eval mindset  
4. ai-news-brief — source list + extraction resilience  
5. ai-daily — GitHub README deep-dive + HN comments  

---

## 10. Next step

Initial code setup when ready:

- Monorepo or `backend/` + `frontend/` layout  
- Mongo models for raw_items + discoveries  
- Stub collectors for the 4 sources  
- One LLM explanation path with JSON schema  
- Minimal feed API + simple React feed cards  

No implementation until setup is explicitly started.
