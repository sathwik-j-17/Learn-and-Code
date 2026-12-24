import asyncio
import logging

from beanie import init_beanie
from pymongo import ASCENDING, AsyncMongoClient
from pymongo.errors import DuplicateKeyError, OperationFailure, PyMongoError

from app.adapters.persistence.documents import (
    DiscoveryDocument,
    EmbeddingDocument,
    IngestRunDocument,
    LlmDailyUsageDocument,
    RawItemDocument,
)
from app.core.settings import Settings

logger = logging.getLogger(__name__)

# Unique indexes that protect ingest/search races. Created after Beanie's own
# indexes so a database that already has duplicates still starts.
_UNIQUE_INDEXES: tuple[tuple[type, str, str], ...] = (
    (RawItemDocument, "content_hash", "raw_items_content_hash_unique"),
    (RawItemDocument, "canonical_url", "raw_items_canonical_url_unique"),
    (DiscoveryDocument, "raw_item_id", "discoveries_raw_item_id_unique"),
)


async def init_db(settings: Settings, attempts: int = 5) -> AsyncMongoClient:
    last: Exception | None = None
    for attempt in range(1, attempts + 1):
        client: AsyncMongoClient = AsyncMongoClient(settings.mongodb_uri)
        try:
            await init_beanie(
                database=client[settings.mongodb_db],
                document_models=[
                    RawItemDocument,
                    DiscoveryDocument,
                    IngestRunDocument,
                    LlmDailyUsageDocument,
                    EmbeddingDocument,
                ],
            )
            await ensure_unique_indexes()
            logger.info("MongoDB initialized db=%s", settings.mongodb_db)
            return client
        except Exception as exc:  # noqa: BLE001 - retry transient startup failures
            last = exc
            logger.warning("MongoDB init attempt %d/%d failed: %s", attempt, attempts, exc)
            await client.close()
            if attempt < attempts:
                await asyncio.sleep(min(2 ** (attempt - 1), 8))
    assert last is not None
    raise last


async def ping_db(client: AsyncMongoClient | None) -> bool:
    if client is None:
        return False
    try:
        await client.admin.command("ping")
        return True
    except PyMongoError:
        logger.warning("MongoDB ping failed")
        return False


async def ensure_unique_indexes() -> None:
    """Promote dedupe keys to unique indexes. Duplicate rows are logged, not fatal."""
    for model, field, name in _UNIQUE_INDEXES:
        collection = model.get_pymongo_collection()
        try:
            await collection.create_index(
                [(field, ASCENDING)], unique=True, name=name
            )
        except DuplicateKeyError:
            logger.error(
                "Cannot create unique index %s: collection %s already has duplicate %s "
                "values. Deduplicate those documents, then restart. The app will keep "
                "running with the existing non-unique index.",
                name,
                collection.name,
                field,
            )
        except OperationFailure as exc:
            # IndexOptionsConflict / already exists with different options.
            logger.warning("unique index %s not applied: %s", name, exc)
