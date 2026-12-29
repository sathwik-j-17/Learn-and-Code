"""Read-only Mongo audit and disposable Qdrant baseline. No model calls."""

import argparse
import sys
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path
from uuid import uuid4

from pydantic import TypeAdapter
from pymongo import MongoClient
from qdrant_client import QdrantClient
from qdrant_client import models as m

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.adapters.qdrant import sparse  # noqa: E402
from app.application.embeddings import DEMO_URLS, embedding_text, passages  # noqa: E402
from app.core.settings import Settings  # noqa: E402
from app.domain.entities import RawItemRecord  # noqa: E402
from app.domain.enums import kind_for  # noqa: E402

TARGET = {"paper": 30, "repo": 20, "model": 20, "news": 15, "blog": 10, "discussion": 5}
LEGACY_TAG = "gemini-embedding-001:256"


def category(raw):
    source = raw.source_type.value
    if source in {"hf_models", "hf_datasets", "hf_spaces"}:
        return "model" if source == "hf_models" else "other"
    if source in {"hf_blog", "simon_willison_blog", "bair_blog"}:
        return "blog"
    return kind_for(raw.source_type).value


def audit(db):
    sample = defaultdict(list)
    sizes = Counter()
    stats = Counter()
    seen = defaultdict(set)
    check = TypeAdapter(RawItemRecord)
    for row in db.raw_items.find().sort("_id", 1):
        stats["total"] += 1
        for field in ("content_hash", "canonical_url"):
            value = row.get(field)
            if value and value in seen[field]:
                stats["duplicate_" + field] += 1
            if value:
                seen[field].add(value)
        stats["full_text"] += bool(row.get("full_text"))
        stats["thin"] += len(row.get("full_text") or row.get("extracted_content", "")) < 200
        if (
            row.get("origin", "collected") != "collected"
            or row.get("visibility", "public") != "public"
        ):
            stats["excluded"] += 1
            continue
        if row["url"] in DEMO_URLS:
            stats["fixture_candidates"] += 1
            continue
        raw = check.validate_python(dict(row, id=str(row["_id"])))
        stats["eligible"] += 1
        key = category(raw)
        if len(sample[key]) < TARGET.get(key, 0):
            sample[key].append(raw)
        for target in (256, 512, 768):
            chunks = passages(raw, target, target // 8)
            sizes[target] += len(chunks)
            body = raw.full_text or raw.extracted_content
            if any(body[p.start : p.end] != p.text for p in chunks):
                raise ValueError("Chunk offsets do not match source")
            if target == 512:
                stats["chunked"] += bool(chunks)
                stats["input_bytes"] += len(embedding_text(raw).encode()) + sum(
                    len(f"{raw.title[:300]}\n{p.section}\n{p.text}".encode()) for p in chunks
                )
    print("Audit", dict(stats), "extra chunks", dict(sizes))
    print("Sample", {k: len(v) for k, v in sample.items() if v})
    return [item for group in sample.values() for item in group]


def baseline(db, sample, cloud=None):
    lookup = {
        r["item_id"]: r["vector"]
        for r in db.item_embeddings.find(
            {"tag": LEGACY_TAG, "item_id": {"$in": [item.id for item in sample]}}
        )
    }
    if len(lookup) != len(sample) or not sample:
        raise ValueError("Missing matching legacy vectors")
    name = "pilot_baseline_" + uuid4().hex
    if cloud is not None and not cloud.qdrant_url:
        raise ValueError("Set QDRANT_URL before using --cloud")
    client = (
        QdrantClient(url=cloud.qdrant_url, api_key=cloud.qdrant_api_key, timeout=30)
        if cloud
        else QdrantClient(":memory:")
    )
    with closing(client):
        if not client.create_collection(
            name,
            vectors_config={"dense": m.VectorParams(size=256, distance=m.Distance.COSINE)},
            sparse_vectors_config={"sparse": m.SparseVectorParams(modifier=m.Modifier.IDF)},
        ):
            raise RuntimeError("Could not create temporary collection")
        try:
            print("Created", name, flush=True)
            points = [
                m.PointStruct(
                    id=i, vector={"dense": lookup[item.id], "sparse": sparse(embedding_text(item))}
                )
                for i, item in enumerate(sample)
            ]
            client.upsert(name, points, wait=True)
            for mode in ("prefix", "body", "self"):
                queries = []
                for i, item in enumerate(sample):
                    if mode == "self":
                        query = lookup[item.id]
                    else:
                        words = (item.title if mode == "prefix" else item.extracted_content).split()
                        query = sparse(" ".join(words[:5]), query=True)
                        if not query.indices:
                            continue
                    queries.append(
                        (
                            i,
                            m.QueryRequest(
                                query=query, using="dense" if mode == "self" else "sparse", limit=10
                            ),
                        )
                    )
                ranks = []
                for start in range(0, len(queries), 25):
                    batch = queries[start : start + 25]
                    results = client.query_batch_points(name, requests=[q for _, q in batch])
                    for (i, _), result in zip(batch, results, strict=True):
                        order = [p.id for p in result.points]
                        ranks.append(order.index(i) + 1 if i in order else 0)
                print(
                    mode,
                    len(ranks),
                    "top1",
                    ranks.count(1),
                    "top10",
                    sum(bool(r) for r in ranks),
                    "MRR@10",
                    round(sum(1 / r for r in ranks if r) / len(ranks), 4) if ranks else None,
                )
        finally:
            if not client.delete_collection(name):
                raise RuntimeError("Verify temporary collection cleanup")
            print("Removed", name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--cloud",
        action="store_true",
        help="Upload only the sample vectors to a new temporary Qdrant Cloud collection",
    )
    args = parser.parse_args()
    cfg = Settings()
    with MongoClient(cfg.mongodb_uri, serverSelectionTimeoutMS=10000) as client:
        database = client[cfg.mongodb_db]
        baseline(database, audit(database), cfg if args.cloud else None)
