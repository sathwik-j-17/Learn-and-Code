"""Read-only inventory by default. --apply N indexes at most N incomplete public items."""

import argparse
import asyncio
import sys
from pathlib import Path

from pydantic import TypeAdapter
from pymongo import AsyncMongoClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.adapters.qdrant import KnowledgeIndex  # noqa: E402
from app.application.embeddings import DEMO_URLS, revision  # noqa: E402
from app.core.settings import Settings  # noqa: E402
from app.domain.entities import RawItemRecord  # noqa: E402


async def inventory(index, name):
    if not await index.db.collection_exists(name):
        return set()
    ids = set()
    cursor = None
    while True:
        rows, cursor = await index.db.scroll(
            name, offset=cursor, limit=256, with_payload=["tag"], with_vectors=False
        )
        for row in rows:
            if not row.payload or row.payload.get("tag") != index.tag:
                raise ValueError(f"Unexpected index generation in {name}. Use fresh collections.")
            ids.add(str(row.id))
        if cursor is None:
            return ids


async def migrate(index, collection, limit=0):
    if limit < 0:
        raise ValueError("Invalid item limit")
    items = await inventory(index, index.items)
    chunks = await inventory(index, index.chunks)
    if limit:
        await index.prepare()
    parse = TypeAdapter(RawItemRecord)
    complete = pending = written = expected = 0
    async for row in collection.find().sort("_id", 1):
        if (
            row.get("origin", "collected") != "collected"
            or row.get("visibility", "public") != "public"
            or row["url"] in DEMO_URLS
        ):
            continue
        raw = parse.validate_python(dict(row, id=str(row["_id"])))
        rev = revision(raw)
        count = len(index.representations(raw))
        expected += count - 1
        ids = [index.point_id(raw.id, rev, i) for i in range(count)]
        present = ids[0] in items
        items.discard(ids[0])
        present = present and chunks.issuperset(ids[1:])
        chunks.difference_update(ids[1:])
        if present:
            complete += 1
        elif written < limit:
            await index.index(raw)
            written += 1
        else:
            pending += 1
    return dict(
        complete_before=complete,
        written=written,
        remaining=pending,
        expected_chunks=expected,
        stale_items=len(items),
        stale_chunks=len(chunks),
    )


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", type=int, default=0, metavar="N")
    args = parser.parse_args()
    cfg = Settings()
    if cfg.embedding_provider != "fastembed" or not cfg.qdrant_url:
        raise ValueError("Configure Qdrant and local FastEmbed first")
    index = KnowledgeIndex(cfg)
    try:
        async with AsyncMongoClient(cfg.mongodb_uri, serverSelectionTimeoutMS=10000) as db:
            print(await migrate(index, db[cfg.mongodb_db].raw_items, args.apply))
    finally:
        await index.db.close()


if __name__ == "__main__":
    asyncio.run(main())
