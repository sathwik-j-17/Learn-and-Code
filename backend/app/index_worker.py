"""Run with python -m app.index_worker. Process historical and newly changed Mongo rows."""

import asyncio
import logging
from datetime import timedelta
from uuid import uuid4

from pymongo import ReturnDocument

from app.adapters.llm.factory import build_llm_client
from app.adapters.llm.gateway_errors import GatewayCreditsExhausted
from app.adapters.persistence.documents import RawItemDocument
from app.adapters.persistence.mappers import raw_doc_to_entity
from app.adapters.qdrant import KnowledgeIndex
from app.application.embeddings import DEMO_URLS, revision
from app.core.database import init_db
from app.core.settings import get_settings
from app.domain.entities import utc_now

logger = logging.getLogger(__name__)


async def process_one(collection, index: KnowledgeIndex) -> bool:
    now = utc_now()
    lease = str(uuid4())
    row = await collection.find_one_and_update(
        {
            "url": {"$nin": list(DEMO_URLS)},
            "$and": [
                {"$or": [{"origin": {"$exists": False}}, {"origin": "collected"}]},
                {"$or": [{"visibility": {"$exists": False}}, {"visibility": "public"}]},
            ],
            "indexed_tag": {"$ne": index.tag},
            "$or": [{"index_after": {"$exists": False}}, {"index_after": {"$lte": now}}],
        },
        {"$set": {"index_lease": lease, "index_after": now + timedelta(minutes=10)}},
        sort=[("_id", 1)],
        return_document=ReturnDocument.AFTER,
    )
    if row is None:
        return False
    owner = {"_id": row["_id"], "index_lease": lease}
    try:
        raw = raw_doc_to_entity(RawItemDocument.model_validate(row))
        count = await index.index(raw)
        # Compare the input at commit time, including fields absent on older documents.
        current = {
            key: row.get(key)
            for key in (
                "content_hash",
                "published_at",
                "collected_at",
                "full_text",
                "title",
                "extracted_content",
                "origin",
                "visibility",
                "tags",
                "source_type",
                "extra",
            )
        }
        updated = await collection.update_one(
            {**owner, **current},
            {
                "$set": {
                    "indexed_tag": index.tag,
                    "indexed_revision": revision(raw),
                    "chunk_count": count,
                },
                "$unset": {
                    "index_lease": "",
                    "index_after": "",
                    "index_attempts": "",
                    "index_error": "",
                },
            },
        )
        if not updated.matched_count:
            await collection.update_one(owner, {"$unset": {"index_lease": "", "index_after": ""}})
    except GatewayCreditsExhausted:
        await collection.update_one(
            owner, {"$unset": {"index_lease": "", "index_after": ""}}
        )
        raise
    except Exception as exc:
        delay = min(3600, 15 * 2 ** min(row.get("index_attempts", 0), 8))
        logger.warning("index failed id=%s error=%s", row["_id"], type(exc).__name__)
        await collection.update_one(
            owner,
            {
                "$inc": {"index_attempts": 1},
                "$set": {
                    "index_error": type(exc).__name__,
                    "index_after": utc_now() + timedelta(seconds=delay),
                },
                "$unset": {"index_lease": ""},
            },
        )
    return True


async def main() -> None:
    cfg = get_settings()
    if not cfg.qdrant_url:
        raise ValueError("Configure QDRANT_URL and QDRANT_API_KEY")
    if cfg.embedding_provider == "langfuse":
        build_llm_client(cfg)
    index = KnowledgeIndex(cfg)
    mongo = await init_db(cfg)
    try:
        await index.prepare()
        while True:
            try:
                processed = await process_one(mongo[cfg.mongodb_db]["raw_items"], index)
            except GatewayCreditsExhausted:
                logger.error("Indexing paused for 15 minutes. Check gateway and provider credits.")
                await asyncio.sleep(900)
                continue
            if not processed:
                await asyncio.sleep(10)
    finally:
        await index.db.close()
        await mongo.close()


if __name__ == "__main__":
    asyncio.run(main())
