# V2 integration pilot

The pilot began at eac0019. The application database was read only. No backfill or application collection changes were made. The figures below describe one snapshot.

## Corpus and migration sizing

Mongo held 881 raw items, 28 discovery records and 881 legacy vectors tagged gemini-embedding-001:256. No duplicate nonempty canonical URLs or content hashes were found. There were 147 records without origin, which the application treats as collected. Excluding 94 web results and the four exact demo collector URLs left 783 items for indexing. Only 9 raw records had full text. For 309 records the best available body had fewer than 200 characters. Check extraction coverage before evaluating detailed paper answers.

| Lexical token target | Overlap | Additional passages | Total points |
| --- | --- | --- | --- |
| 256 | 32 | 765 | 1548 |
| 512 | 64 | 418 | 1201 |
| 768 | 96 | 382 | 1165 |

At 512, 209 items yielded passages and all offsets reproduced the input text. The item and passage inputs totaled 1,535,002 UTF-8 bytes. This is not a tokenizer count. At 1,536 float32 dimensions, 1,201 dense vectors need roughly 7 MiB before sparse features, metadata, indexes, replication and other overhead. Keep 512 as a provisional setting until semantic evaluation.

## Reproducing the checks

Run from backend with the existing environment. The probes below do not call an inference provider.

- Run `uv run python scripts/check_mongo.py` to create a disposable Mongo database with synthetic records and an in-memory Qdrant index. A reader could not access another user's thread. Exactly one of 12 concurrent claims won. Release, two-page ordering, eligibility, checkpointing and reindexing after a full-text change passed. The database user needs collection creation, indexing and dropCollection access. Only the probe's collections are removed.
- Run `uv run python scripts/check_qdrant.py` to create two randomly named temporary Cloud collections with synthetic data. Both had nine payload indexes. The smoke test covered 1,536-dimensional dense vectors, sparse retrieval, repeated upserts, metadata filters, passage lookup and deletion. One filtered hybrid query took 428 ms from the development machine. This single observation excludes inference and is not a latency benchmark.
- Run `uv run python scripts/audit_retrieval.py` to scan Mongo and reproduce the baseline in memory. The optional `--cloud` uploads only the sample's existing dense vectors and derived sparse features with numeric point IDs to a disposable Cloud collection. No document text or user chat is uploaded. Each probe removes the temporary collections it created on exit.

The deterministic sample used the first eligible items by Mongo ID in six buckets. It included 30 papers, 20 repositories, 20 models, 15 news items, 10 blogs and 5 discussions. Both local and Cloud returned the same results.

| Probe | Queries | First result matched | Top 10 included source | MRR@10 |
| --- | --- | --- | --- | --- |
| First five title words | 100 | 100 | 100 | 1.0000 |
| First five extract words with searchable terms | 90 | 79 | 90 | 0.9263 |
| Legacy dense vector self lookup | 100 | 100 | 100 | 1.0000 |

These are known-item tests with overlapping source text or identical vectors. They cannot establish relevance on new questions, compare embedding models or measure answer quality.

## Gateway blocker and next run

Model discovery succeeded. Both embedding and chat probes returned HTTP 429 with credit_balance_exhausted. The application now distinguishes account exhaustion from transient rate limits. The worker releases the current lease and pauses for 15 minutes without marking every item failed.

After restoring the configured connection's credits, verify one query embedding and structured generation before starting any worker. Use an isolated index generation for the paid sample. Measure independently labeled retrieval and citation quality, actual usage and cost. Do not mix legacy and new vectors. Keep the full backfill disabled until the pilot has passed.
