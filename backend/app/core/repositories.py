"""Persistence factory: Mongo in production, swapped for memory repos in tests."""

from app.adapters.persistence import (
    MongoDiscoveryRepository,
    MongoEmbeddingStore,
    MongoIngestRunRepository,
    MongoRawItemRepository,
    MongoTokenLedger,
)
from app.core.settings import Settings


def build_repositories(settings: Settings) -> dict[str, object]:  # noqa: ARG001
    return {
        "raw_items": MongoRawItemRepository(),
        "discoveries": MongoDiscoveryRepository(),
        "ingest_runs": MongoIngestRunRepository(),
        "embeddings": MongoEmbeddingStore(),
        "ledger": MongoTokenLedger(),
    }
