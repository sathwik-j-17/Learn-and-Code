"""Build the optional Gemini embedder from Settings."""

from app.adapters.embeddings.gemini import GeminiEmbedder
from app.adapters.llm.budget import TokenLedger
from app.core.settings import Settings
from app.domain.ports import Embedder


def build_embedder(settings: Settings, ledger: TokenLedger | None = None) -> Embedder | None:
    """Gemini embeddings when a key is set and not switched off; otherwise None."""
    if not settings.embeddings_enabled or not settings.gemini_api_key:
        return None
    return GeminiEmbedder(
        settings.gemini_api_key,
        model=settings.gemini_embedding_model,
        base_url=settings.gemini_embedding_base_url,
        dimensions=settings.embedding_dimensions,
        daily_cap=settings.embed_daily_cap,
        ledger=ledger,
    )
