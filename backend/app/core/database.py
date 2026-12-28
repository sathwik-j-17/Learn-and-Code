import logging

from beanie import init_beanie
from pymongo import AsyncMongoClient

from app.adapters.persistence.documents import (
    BookmarkDocument,
    ChatThreadDocument,
    ChatTurnDocument,
    DiscoveryDocument,
    EmbeddingDocument,
    IngestRunDocument,
    ItemFeedbackDocument,
    LlmDailyUsageDocument,
    RawItemDocument,
    RefreshTokenDocument,
    UserDocument,
)
from app.core.settings import Settings

logger = logging.getLogger(__name__)


async def _drop_obsolete_chat_indexes(client: AsyncMongoClient, db_name: str) -> None:
    """Slice 2 created a full unique item index. The redesign uses a partial unique index."""
    collection = client[db_name]["chat_threads"]
    try:
        info = await collection.index_information()
    except Exception:
        return
    current = info.get("user_id_1_mode_1_item_id_1")
    if current is None:
        return
    partial = current.get("partialFilterExpression")
    if current.get("unique") and not partial:
        await collection.drop_index("user_id_1_mode_1_item_id_1")
        logger.info("Dropped obsolete chat_threads item index")


async def init_db(settings: Settings) -> AsyncMongoClient:
    client: AsyncMongoClient = AsyncMongoClient(settings.mongodb_uri)
    await _drop_obsolete_chat_indexes(client, settings.mongodb_db)
    await init_beanie(
        database=client[settings.mongodb_db],
        document_models=[
            RawItemDocument,
            DiscoveryDocument,
            IngestRunDocument,
            LlmDailyUsageDocument,
            EmbeddingDocument,
            UserDocument,
            RefreshTokenDocument,
            ChatThreadDocument,
            ChatTurnDocument,
            BookmarkDocument,
            ItemFeedbackDocument,
        ],
    )
    logger.info("MongoDB initialized db=%s", settings.mongodb_db)
    return client
