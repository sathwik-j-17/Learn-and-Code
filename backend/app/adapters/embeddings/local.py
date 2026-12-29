"""Local-only BGE inference. Download weights explicitly before serving requests."""

import asyncio
from collections.abc import Sequence
from functools import lru_cache
from pathlib import Path
from threading import Lock

from app.application.embeddings import Passage
from app.core.settings import Settings
from app.domain.errors import EmbeddingError

CACHE = Path(__file__).resolve().parents[3] / "data" / "models"
MODEL = "BAAI/bge-base-en-v1.5"


def load_model(download: bool = False):
    from fastembed import TextEmbedding

    return TextEmbedding(MODEL, cache_dir=str(CACHE), threads=2, local_files_only=not download)


class LocalEmbedder:
    model = MODEL

    def __init__(self, cfg: Settings):
        if cfg.embedding_model != MODEL or cfg.embedding_dimensions != 768:
            raise ValueError("Local BGE requires BAAI/bge-base-en-v1.5 and 768 dimensions")
        self.tag = f"fastembed:{MODEL}:768:{cfg.embedding_version}"
        self.engine = load_model()
        from tokenizers import Tokenizer

        self.tokenizer = Tokenizer.from_str(self.engine.model.tokenizer.to_str())
        self.tokenizer.no_padding()
        self.tokenizer.no_truncation()
        self.lock = Lock()
        self.cached_query = lru_cache(maxsize=256)(self._query)

    def _batch(self, texts: Sequence[str]) -> list[list[float]]:
        import numpy as np

        with self.lock:
            vectors = list(self.engine.embed(list(texts), batch_size=8))
        if len(vectors) != len(texts) or any(
            v.shape != (768,) or not np.isfinite(v).all() or not v.any() for v in vectors
        ):
            raise EmbeddingError("Invalid BGE response")
        return [v.tolist() for v in vectors]

    def _query(self, text: str) -> tuple[float, ...]:
        return tuple(
            self._batch(["Represent this sentence for searching relevant passages: " + text])[0]
        )

    async def embed_query(self, text: str) -> list[float]:
        return list(await asyncio.to_thread(self.cached_query, text.strip()[:3200]))

    async def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        return await asyncio.to_thread(self._batch, texts)

    def offsets(self, text: str):
        return self.tokenizer.encode(text, add_special_tokens=False).offsets

    def trim(self, text: str, limit: int = 510) -> str:
        offsets = self.offsets(text)
        return text if len(offsets) <= limit else text[: offsets[limit - 1][1]]

    def split(self, title: str, part: Passage, target: int, overlap: int):
        prefix = self.trim(f"{title}\n{part.section}", 80)
        width = min(target, 510 - len(self.offsets(prefix)))
        tokens = self.offsets(part.text)
        start = 0
        while start < len(tokens):
            end = min(start + width, len(tokens))
            left, right = tokens[start][0], tokens[end - 1][1]
            text = self.trim(prefix + "\n" + part.text[left:right])
            yield (
                text,
                Passage(part.section, part.start + left, part.start + right, part.text[left:right]),
            )
            if end == len(tokens):
                break
            start = end - min(overlap, width // 3)


if __name__ == "__main__":
    print("Downloaded", MODEL, "dimensions", len(next(load_model(download=True).embed(["probe"]))))
