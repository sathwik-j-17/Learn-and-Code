"""Validate V2 leases, pagination and worker checkpoints in a disposable Mongo database."""

import asyncio
import sys
from pathlib import Path
from uuid import uuid4

from beanie import init_beanie
from pymongo import AsyncMongoClient
from qdrant_client import AsyncQdrantClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.adapters.persistence.chats import MongoChatThreadRepository  # noqa: E402
from app.adapters.persistence.documents import ChatThreadDocument, RawItemDocument  # noqa: E402
from app.adapters.persistence.mongo import MongoRawItemRepository  # noqa: E402
from app.adapters.qdrant import KnowledgeIndex  # noqa: E402
from app.core.settings import Settings  # noqa: E402
from app.domain.chat import ChatThread, ChatThreadMode  # noqa: E402
from app.domain.entities import utc_now  # noqa: E402
from app.index_worker import process_one  # noqa: E402
from scripts.check_qdrant import Probe  # noqa: E402


async def check_threads():
    repo = MongoChatThreadRepository()
    first, second = [
        await repo.create(
            ChatThread(id="", user_id="probe", mode=ChatThreadMode.LIBRARY, title=title)
        )
        for title in ("First", "Second")
    ]
    page, cursor = await repo.list_for_user("probe", hide_empty=False, limit=1)
    rest, _ = await repo.list_for_user("probe", hide_empty=False, limit=1, cursor=cursor)
    if not cursor or [t.id for t in [*page, *rest]] != [second.id, first.id]:
        raise RuntimeError("Chat cursor skipped or duplicated a thread")
    contenders = await asyncio.gather(
        *(
            MongoChatThreadRepository().claim(first.id, "probe", str(i), str(i), "Synthetic")
            for i in range(12)
        )
    )
    if sum(contenders) != 1 or await repo.get(first.id, "other"):
        raise RuntimeError("Lease or ownership isolation failed")
    await repo.release(first.id, "probe", str(contenders.index(True)))
    if not await repo.claim(first.id, "probe", "next", "next", "Test"):
        raise RuntimeError("Lease did not release")
    print("PASS chat ownership, pagination, 12 concurrent claims, lease release")


async def check_worker(db, cfg):
    local = AsyncQdrantClient(":memory:")
    index = KnowledgeIndex(cfg, local, Probe(cfg.embedding_dimensions))
    try:
        await index.prepare()
        row = {
            "source_name": "test",
            "source_type": "arxiv",
            "title": "Retrieval methods",
            "url": "https://example.org",
            "extracted_content": "Dense retrieval. " * 200,
            "content_hash": "probe",
            "collected_at": utc_now(),
        }
        result = await db.raw_items.insert_one(dict(row))
        await db.raw_items.insert_many([{**row, "origin": "web"}, {**row, "visibility": "private"}])
        if not await process_one(db.raw_items, index) or await process_one(db.raw_items, index):
            raise RuntimeError("Unexpected eligible item count")
        saved = await db.raw_items.find_one({"_id": result.inserted_id})
        if saved.get("indexed_tag") != index.tag or not saved.get("chunk_count"):
            raise RuntimeError("Indexing did not checkpoint")
        await MongoRawItemRepository().set_full_text(
            str(result.inserted_id), "A new passage. " * 200
        )
        if not await process_one(db.raw_items, index):
            raise RuntimeError("Content change missed")
        changed = await db.raw_items.find_one({"_id": result.inserted_id})
        if changed.get("indexed_revision") in (None, saved["indexed_revision"]):
            raise RuntimeError("Stale revision")
        print("PASS worker eligibility, checkpoint and content revision")
    finally:
        await local.close()


async def main():
    cfg = Settings()
    client = AsyncMongoClient(cfg.mongodb_uri, serverSelectionTimeoutMS=10000)
    name = "pilot_" + uuid4().hex
    db = client[name]
    created = False
    try:
        await db.create_collection("pilot_marker")
        created = True
        await init_beanie(database=db, document_models=[ChatThreadDocument, RawItemDocument])
        await check_threads()
        await check_worker(db, cfg)
    finally:
        try:
            if created:
                for collection in ("raw_items", "chat_threads", "pilot_marker"):
                    await db.drop_collection(collection)
                if await db.list_collection_names():
                    raise RuntimeError(f"Verify pilot cleanup in {name}")
                print("Removed test collections from", name)
        finally:
            await client.close()


if __name__ == "__main__":
    asyncio.run(main())
