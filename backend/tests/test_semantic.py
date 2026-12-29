import math

import httpx
import pytest
from qdrant_client import AsyncQdrantClient

from app.adapters.embeddings.gateway import GatewayEmbedder
from app.adapters.qdrant import KnowledgeIndex
from app.application.embeddings import passages
from app.application.search import SearchFilters
from app.domain.entities import RawItemRecord, utc_now
from app.domain.enums import ProcessingStatus, SourceType
from app.domain.errors import EmbeddingError
from tests.conftest import IsolatedSettings

CONCEPTS = ["vector", "database", "retrieval", "cooking", "recipe"]


class FakeEmbedder:
    """A bag of concept words: texts about the same concept are close, others are not."""

    model = "fake"
    tag = "fake:5"

    def __init__(self) -> None:
        self.document_calls = 0
        self.query_calls = 0
        self.fail = False

    @staticmethod
    def _vector(text: str) -> list[float]:
        lowered = text.lower()
        vec = [1.0 if c in lowered else 0.0 for c in CONCEPTS]
        # "embedding store" is a synonym for the vector/database concepts
        if "embedding store" in lowered:
            vec[0] = vec[1] = 1.0
        norm = math.sqrt(sum(x * x for x in vec)) or 1.0
        return [x / norm for x in vec]

    async def embed_documents(self, texts):
        self.document_calls += 1
        if self.fail:
            raise EmbeddingError("down")
        return [self._vector(t) for t in texts]

    async def embed_query(self, text):
        self.query_calls += 1
        if self.fail:
            raise EmbeddingError("down")
        return self._vector(text)


def _item(item_id: str, title: str, extract: str = "", source=SourceType.ARXIV) -> RawItemRecord:
    return RawItemRecord(
        id=item_id,
        source_name="s",
        source_type=source,
        title=title,
        url=f"https://e.com/{item_id}",
        extracted_content=extract,
        content_hash=item_id,
        processing_status=ProcessingStatus.COLLECTED,
        collected_at=utc_now(),
    )


@pytest.fixture
async def index(container):
    cfg = IsolatedSettings(embedding_dimensions=5)
    fake = FakeEmbedder()
    db = AsyncQdrantClient(":memory:")
    value = KnowledgeIndex(cfg, db, fake)
    await value.prepare()
    container.vector_index = value
    yield value
    await db.close()


async def test_hybrid_search_and_reindex(container, index):
    raw = _item("a", "Qdrant", "An embedding store for retrieval.")
    await container.raw_items.save(raw)
    await index.index(raw)
    await index.index(raw)
    assert (await index.db.count(index.items)).count == 1
    search = container.local_search()
    result = await search.execute("vector database")
    assert [h.record.id for h in result.hits] == ["a"]
    assert not (
        await search.execute("vector database", filters=SearchFilters(kinds=frozenset({"repo"})))
    ).hits
    raw.full_text = "recipe"
    assert not (await search.execute("vector database")).hits


async def test_passages_are_scoped_and_reproducible(index):
    raw = _item("a", "Paper", "# Abstract\n" + "vector database " * 800)
    other = _item("b", "Paper", "cooking " * 600)
    parts = passages(raw)
    assert len(parts) > 1
    assert all(p.text == raw.extracted_content[p.start : p.end] for p in parts)
    await index.index(raw)
    await index.index(other)
    assert "vector" in await index.evidence(raw, "database", 400)
    raw.full_text = "changed"
    assert not await index.evidence(raw, "database", 400)


async def test_outage_uses_keywords(container, index):
    await container.raw_items.save(_item("a", "Vector database"))
    index.embedder.fail = True
    assert (await container.local_search().execute("vector")).hits


async def test_invalid_embedding_response():
    cfg = IsolatedSettings(
        ai_gateway_base_url="https://gateway.test/openai/v1",
        ai_gateway_api_key="test",
        embedding_dimensions=2,
    )

    def handler(request):
        assert request.url.path == "/openai/v1/embeddings"
        return httpx.Response(200, json={"data": [{"index": 0, "embedding": [0.0]}]})

    with pytest.raises(EmbeddingError):
        await GatewayEmbedder(cfg, httpx.MockTransport(handler)).embed_query("example")


def test_rejects_partial_configuration():
    with pytest.raises(ValueError):
        IsolatedSettings(qdrant_url="https://qdrant.test")
    with pytest.raises(ValueError):
        IsolatedSettings(chunk_target_tokens=64, chunk_overlap_tokens=64)


async def test_migration_resumes_and_repairs_partial_item(index):
    from dataclasses import asdict

    from scripts.migrate_qdrant import migrate

    class Rows:
        collected_at = utc_now()

        def find(self):
            return self

        async def sort(self, *args):
            for i, origin in enumerate(("collected", "web", "collected")):
                item = _item(str(i), "Vector database", "retrieval " * 200)
                item.collected_at = self.collected_at
                yield {**asdict(item), "_id": item.id, "origin": origin}

    rows = Rows()
    assert (await migrate(index, rows))["remaining"] == 2
    assert (await index.db.count(index.items)).count == 0
    first = await migrate(index, rows, 1)
    assert first["written"] == 1 and first["remaining"] == 1
    second = await migrate(index, rows, 1)
    assert second["written"] == 1 and second["remaining"] == 0
    assert (await migrate(index, rows, 10))["written"] == 0
    points, _ = await index.db.scroll(index.chunks, limit=1)
    await index.db.delete(index.chunks, [points[0].id], wait=True)
    assert (await migrate(index, rows, 1))["written"] == 1
    assert (await migrate(index, rows))["complete_before"] == 2
    assert (await index.db.count(index.items)).count == 2
