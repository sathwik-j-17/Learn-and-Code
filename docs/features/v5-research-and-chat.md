# V5 — Research sources, chatbot & “ask about a paper/concept”

**Status:** `in_progress` (library chat, papers in feed, and per-user chat threads exist. Next selected slices: [ask paper](./now-05-ask-paper.md), [ask concept](./now-06-ask-concept.md))  
**Depends on:** V2 user context; enough discoveries for retrieval to matter  
**Includes:** original overview “V3 research coverage” + conversational companion foundations

## 1. Problem & goals

Headlines are not enough for builders who need paper-level understanding. V5 adds:

1. Broader research intake (arXiv, HF Daily Papers, etc.)
2. An in-app chatbot over Radar’s knowledge
3. Targeted Q&A: “Explain this paper” / “What is harness engineering?” with citations

## 2. User stories

- As a researcher, I see new arXiv / HF papers explained for practical impact.
- As a user, I open Chat and ask “What changed in agent memory this week?”
- As a user, I paste `arxiv.org/abs/....` and get a grounded brief with links to stored extracts.
- As a user, I ask “What is MCP?” and get an answer composed from Radar discoveries + clear gaps.

## 3. Functional requirements

### 3.1 Research collectors

| Source | Notes |
|---|---|
| arXiv API | `cs.AI`, `cs.LG`, `cs.CL`, `cs.CV` (configurable) |
| Hugging Face Daily Papers | Community-voted signal |
| Papers with Code | Optional enrichment (code + benchmarks) |

Paper explanation requirements:

- Prefer abstract + selected sections if PDF parse available; otherwise abstract-only with uncertainty
- Practical implications section mandatory (“who should care”, “what to try”)
- Never invent benchmark numbers

### 3.2 Knowledge index (RAG)

Build a retrieval index over:

- Discovery fields (summary, deep_dive, why_it_matters)
- Raw extracts (chunked)
- Optional paper chunks

Pipeline:

```text
upsert discovery/raw → embed chunks → vector store
chat query → retrieve top-k → LLM answer with citations → log
```

### 3.3 Chatbot

- Authenticated chat sessions (`thread_id`)
- Modes:
  - **Radar chat** — general questions over index + optional web deny-by-default
  - **Ask paper** — input arXiv id / URL / PDF upload (upload can be V5.1)
  - **Ask concept** — concept name → definition + related discoveries timeline
- Answers must include **citations** (`discovery_id` / `raw_item_id` / external URL)
- If evidence missing: say so; do not fabricate
- Safety: refuse harmful dual-use detailed guidance per policy

### 3.4 APIs (proposed)

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/v1/feed?category=Research` | Existing feed filter |
| POST | `/api/v1/chat/threads` | Create thread |
| POST | `/api/v1/chat/threads/{id}/messages` | Send message (SSE optional) |
| GET | `/api/v1/chat/threads/{id}` | History |
| POST | `/api/v1/ask/paper` | `{ arxiv_id \| url }` |
| POST | `/api/v1/ask/concept` | `{ concept }` |

## 4. Non-functional

- Latency: first chat token < 3s target when streamed
- Cost: retrieve before generate; cap chunks; cache frequent concept answers
- Eval set: 50 hand-labelled Q&A pairs; citation precision tracked
- PII: do not index user private submissions without consent

## 5. Data model

```text
embedding_chunks
  id, source_type, parent_id, text, embedding, metadata

chat_threads
  id, user_id, mode, title, pinned, summary, created_at

chat_turns
  id, thread_id, user_id, seq, question, answer, sources[], created_at

paper_documents (optional)
  id, arxiv_id, title, abstract, parsed_sections?, status
```

## 6. UI / UX

- Chat drawer / page with citation chips that open discoveries
- “Ask about this” button on Research cards
- Concept page: short definition + related feed items

## 7. Dependencies

| Dependency | Why |
|---|---|
| Embedding API (OpenAI/Groq-compatible/local) | Vectors |
| Vector DB: MongoDB Atlas Vector / pgvector / Qdrant / Chroma | Retrieval |
| arXiv API | Papers |
| Optional PDF parse (`pymupdf`) | Deep paper mode |
| SSE/WebSocket | Streaming chat |

Decision needed via ADR: vector store choice (Mongo-first vs Postgres+pgvector).

## 8. Implementation notes

New ports:

- `Embedder.embed(texts) -> vectors`
- `ChunkRepository.similarity_search(query_vec, k)`
- `ChatService.answer(thread, message)`
- `PaperIngestor.ingest(arxiv_id)`

Keep RAG orchestration in `application/` — not inside FastAPI routes.

Suggested package layout:

```text
backend/app/application/chat.py
backend/app/application/ask_paper.py
backend/app/adapters/research/arxiv.py
backend/app/adapters/embeddings/
backend/app/adapters/vector/
```

## 9. Test plan

- Retrieval unit tests with fixture embeddings
- Citation required: mock LLM that omits citations → validator fails / retries
- Ask-paper with missing arXiv → clean 404
- Prompt injection tests: retrieved content attempts to override system rules

## 10. Exit criteria

- [ ] At least one research source live in feed
- [ ] Chat returns answers with ≥1 citation on in-index questions
- [ ] Ask-paper flow works for a known arXiv id
- [ ] Ask-concept returns related discoveries list
- [ ] Eval smoke set documented with scores

## 11. Out of scope

- Full multi-agent research automation
- Fine-tuning custom models
- Guaranteed correctness on frontier papers (always uncertainty)

## 12. Open questions

- Streaming transport: SSE vs WebSocket?
- PDF upload in V5.0 or V5.1?
- Default vector store?
