"""Test Qdrant Cloud using two temporary collections and synthetic data only."""

import asyncio
import sys
from pathlib import Path
from time import perf_counter
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.adapters.qdrant import KnowledgeIndex  # noqa: E402
from app.core.settings import Settings  # noqa: E402
from app.domain.entities import RawItemRecord, utc_now  # noqa: E402
from app.domain.enums import ProcessingStatus, SourceType  # noqa: E402


class Probe:
    tag = "synthetic"
    model = "synthetic"

    def __init__(self, dimensions):
        self.vector = [1.0] + [0.0] * (dimensions - 1)

    async def embed_documents(self, texts):
        return [self.vector for _ in texts]

    async def embed_query(self, text):
        return self.vector


async def run(cfg: Settings, client=None):
    if not cfg.qdrant_url and client is None:
        raise ValueError("QDRANT_URL required")
    prefix = "pilot_" + uuid4().hex
    names = [prefix + "_items", prefix + "_chunks"]
    config = cfg.model_copy(
        update={"qdrant_items_collection": names[0], "qdrant_chunks_collection": names[1]}
    )
    index = KnowledgeIndex(config, client, Probe(cfg.embedding_dimensions))
    db = index.db
    created = []
    try:
        # Only clean up collections successfully created by this run.
        from qdrant_client import models as m

        for name in names:
            if not await db.create_collection(
                name,
                vectors_config={
                    "dense": m.VectorParams(
                        size=cfg.embedding_dimensions, distance=m.Distance.COSINE
                    )
                },
                sparse_vectors_config={"sparse": m.SparseVectorParams(modifier=m.Modifier.IDF)},
            ):
                raise RuntimeError("Could not provision isolated collection")
            created.append(name)
            print("Created", name, flush=True)
        await index.prepare()
        for name in names:
            info = await db.get_collection(name)
            if client is None and len(info.payload_schema) != 9:
                raise RuntimeError("Missing filter indexes")
        raw = RawItemRecord(
            id="probe",
            title="Retrieval example",
            source_name="test",
            source_type=SourceType.ARXIV,
            url="https://example.org",
            content_hash="probe",
            processing_status=ProcessingStatus.COLLECTED,
            collected_at=utc_now(),
            extracted_content="Retrieval and indexing. " * 350,
        )
        count = await index.index(raw)
        await index.index(raw)
        if (
            not count
            or (await db.count(index.items)).count != 1
            or (await db.count(index.chunks)).count != count
        ):
            raise RuntimeError("Repeat upsert changed point count")
        start = perf_counter()
        hits = await index.query("retrieval", 5, kinds=["paper"], sources=["arxiv"], days=7)
        elapsed = round((perf_counter() - start) * 1000)
        if len(hits) != 1 or hits[0]["item_id"] != raw.id:
            raise RuntimeError("Filtered hybrid query missed the probe")
        if await index.query("retrieval", 5, kinds=["repo"]):
            raise RuntimeError("Filter mismatch")
        if "indexing" not in await index.evidence(raw, "indexing", 400):
            raise RuntimeError("Passage lookup failed")
        await db.delete(
            index.items,
            points_selector=m.FilterSelector(
                filter=m.Filter(
                    must=[m.FieldCondition(key="item_id", match=m.MatchValue(value=raw.id))]
                )
            ),
            wait=True,
        )
        if (await db.count(index.items)).count:
            raise RuntimeError("Deletion failed")
        print(f"PASS dimensions={cfg.embedding_dimensions} chunks={count} query_ms={elapsed}")
    finally:
        try:
            results = await asyncio.gather(
                *(db.delete_collection(n) for n in created), return_exceptions=True
            )
            if any(r is not True for r in results):
                raise RuntimeError("Verify temporary collection cleanup")
            print("Temporary collections removed:", len(created))
        finally:
            if client is None:
                await db.close()


if __name__ == "__main__":
    asyncio.run(run(Settings()))
