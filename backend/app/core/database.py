import logging

from beanie import init_beanie
from pymongo import AsyncMongoClient

from app.adapters.persistence.documents import (
    DiscoveryDocument,
    EmbeddingDocument,
    IngestRunDocument,
    LlmDailyUsageDocument,
    RawItemDocument,
    RefreshTokenDocument,
    UserDocument,
)
from app.core.settings import Settings

logger = logging.getLogger(__name__)


async def init_db(settings: Settings) -> AsyncMongoClient:
    client: AsyncMongoClient = AsyncMongoClient(settings.mongodb_uri)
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
        ],
    )
    logger.info("MongoDB initialized db=%s", settings.mongodb_db)
    return client
