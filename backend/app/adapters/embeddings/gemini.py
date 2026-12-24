"""Gemini text embeddings (free tier). Used only for meaning-based search.

``gemini-embedding-001`` returns unit vectors only at its default 3072 dimensions; shorter
ones (we use 256 to keep Mongo small) must be normalised by the caller, done here. The API key
goes in a header and is never logged. Free-tier content may be used by Google to improve its
products (see docs/search.md), so only public feed text and the reader's search text are sent.
"""

import logging
import math
from collections.abc import Sequence

import httpx

from app.adapters.llm.budget import InMemoryTokenLedger, TokenLedger
from app.domain.entities import utc_now
from app.domain.errors import EmbeddingError

logger = logging.getLogger(__name__)

BATCH_LIMIT = 100


class GeminiEmbedder:
    def __init__(
        self,
        api_key: str,
        *,
        model: str = "gemini-embedding-001",
        base_url: str = "https://generativelanguage.googleapis.com/v1beta",
        dimensions: int = 256,
        daily_cap: int = 800,
        timeout_seconds: float = 20.0,
        transport: httpx.AsyncBaseTransport | None = None,
        ledger: TokenLedger | None = None,
    ) -> None:
        self.model = model
        self.dimensions = dimensions
        self._api_key = api_key
        self._base_url = base_url.rstrip("/")
        self._daily_cap = daily_cap
        self._timeout = timeout_seconds
        self._transport = transport
        self._ledger = ledger or InMemoryTokenLedger()

    @property
    def tag(self) -> str:
        """Identifies the vector space: vectors from another model or size are not comparable."""
        return f"{self.model}:{self.dimensions}"

    def _day_key(self) -> str:
        return f"embed:{utc_now().strftime('%Y-%m-%d')}"

    async def used_today(self) -> int:
        return await self._ledger.used(self._day_key())

    async def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        return await self._embed(list(texts), "RETRIEVAL_DOCUMENT")

    async def embed_query(self, text: str) -> list[float]:
        return (await self._embed([text], "RETRIEVAL_QUERY"))[0]

    async def _embed(self, texts: list[str], task_type: str) -> list[list[float]]:
        out: list[list[float]] = []
        for start in range(0, len(texts), BATCH_LIMIT):
            chunk = texts[start : start + BATCH_LIMIT]
            reserved = False
            if self._daily_cap > 0:
                reserved = await self._ledger.try_reserve(
                    self._day_key(), len(chunk), self._daily_cap
                )
                if not reserved:
                    raise EmbeddingError("daily embedding cap reached")
            try:
                out.extend(await self._call(chunk, task_type))
            except Exception:
                if reserved:
                    await self._ledger.add(self._day_key(), -len(chunk))
                raise
        return out

    async def _call(self, texts: list[str], task_type: str) -> list[list[float]]:
        body = {
            "requests": [
                {
                    "model": f"models/{self.model}",
                    "content": {"parts": [{"text": text}]},
                    "taskType": task_type,
                    "outputDimensionality": self.dimensions,
                }
                for text in texts
            ]
        }
        try:
            async with httpx.AsyncClient(
                timeout=self._timeout, transport=self._transport
            ) as client:
                response = await client.post(
                    f"{self._base_url}/models/{self.model}:batchEmbedContents",
                    headers={"x-goog-api-key": self._api_key, "Content-Type": "application/json"},
                    json=body,
                )
                response.raise_for_status()
                data = response.json()
        except httpx.HTTPStatusError as exc:
            raise EmbeddingError(f"embedding API returned HTTP {exc.response.status_code}") from exc
        except (httpx.HTTPError, ValueError) as exc:
            raise EmbeddingError(f"embedding request failed: {type(exc).__name__}") from exc
        vectors = [e.get("values") or [] for e in data.get("embeddings") or []]
        if len(vectors) != len(texts) or any(len(v) != self.dimensions for v in vectors):
            raise EmbeddingError("embedding API returned an unexpected shape")
        return [_normalise(v) for v in vectors]


def _normalise(vector: list[float]) -> list[float]:
    norm = math.sqrt(sum(x * x for x in vector))
    if norm == 0:
        return vector
    return [x / norm for x in vector]
