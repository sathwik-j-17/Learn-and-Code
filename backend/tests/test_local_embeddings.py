import numpy as np
import pytest
from tokenizers import Tokenizer, models, pre_tokenizers

from app.adapters.embeddings import local
from app.application.embeddings import Passage
from app.core.settings import Settings
from app.domain.errors import EmbeddingError


class Engine:
    def __init__(self):
        self.calls = 0
        self.model = self
        self.tokenizer = Tokenizer(models.WordLevel({"[UNK]": 0}, unk_token="[UNK]"))
        self.tokenizer.pre_tokenizer = pre_tokenizers.Whitespace()

    def embed(self, texts, batch_size):
        self.calls += 1
        return [np.ones(768) for _ in texts]


@pytest.fixture
def embedder(monkeypatch):
    monkeypatch.setattr(local, "load_model", Engine)
    return local.LocalEmbedder(Settings(_env_file=None))


async def test_cache_is_bounded_and_vectors_are_independent(embedder):
    vector = await embedder.embed_query("example")
    vector[0] = 0
    assert (await embedder.embed_query("example"))[0] == 1
    assert embedder.engine.calls == 1
    assert embedder.cached_query.cache_info().maxsize == 256
    assert len(await embedder.embed_documents(["a", "b"])) == 2


def test_model_token_budget_and_offsets(embedder):
    body = ("C++ example? " * 350).strip()
    rows = list(embedder.split("Title " * 120, Passage("Summary", 0, len(body), body), 512, 64))
    assert len(rows) > 1
    assert rows[-1][1].end == len(body)
    for text, part in rows:
        assert len(embedder.offsets(text)) <= 510
        assert body[part.start : part.end] == part.text


async def test_invalid_vectors_never_reach_index(embedder):
    embedder.engine.embed = lambda texts, batch_size: [np.zeros(768)]
    with pytest.raises(EmbeddingError):
        await embedder.embed_query("empty")


def test_incompatible_dimensions_rejected_before_loading():
    with pytest.raises(ValueError, match="768"):
        local.LocalEmbedder(Settings(_env_file=None, embedding_dimensions=1536))


def test_sparse_query_ignores_filler_but_keeps_technical_names():
    from app.adapters.qdrant import sparse

    query = sparse("How do I use Qwen3.5", query=True)
    assert query.indices == sparse("use Qwen3.5", query=True).indices
    assert sparse("Qwen3.5", query=True).indices[0] in query.indices
