import math
from collections.abc import Sequence

import httpx

from app.adapters.llm.gateway_errors import check_credits
from app.core.settings import Settings
from app.domain.errors import EmbeddingError


class GatewayEmbedder:
    def __init__(self, cfg: Settings, transport: httpx.AsyncBaseTransport | None = None):
        self.cfg = cfg
        self.transport = transport
        self.tag = f"{cfg.embedding_model}:{cfg.embedding_dimensions}:{cfg.embedding_version}"

    async def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        cfg = self.cfg
        async with httpx.AsyncClient(
            timeout=cfg.llm_timeout_seconds, transport=self.transport
        ) as client:
            response = await client.post(
                cfg.ai_gateway_base_url.rstrip("/") + "/embeddings",
                headers={"Authorization": f"Bearer {cfg.ai_gateway_api_key}"},
                json={
                    "input": list(texts),
                    "model": cfg.embedding_model,
                    "dimensions": cfg.embedding_dimensions,
                },
            )
            check_credits(response)
            response.raise_for_status()
            rows = sorted(response.json()["data"], key=lambda row: row["index"])
        if [r["index"] for r in rows] != list(range(len(texts))):
            raise EmbeddingError("Embedding response indexes do not match inputs")
        vectors = [row["embedding"] for row in rows]
        for vector in vectors:
            if (
                len(vector) != cfg.embedding_dimensions
                or not any(vector)
                or not all(math.isfinite(x) for x in vector)
            ):
                raise EmbeddingError("Invalid embedding values or dimensions")
        return vectors

    async def embed_query(self, text: str) -> list[float]:
        return (await self.embed_documents([text[:3200]]))[0]
