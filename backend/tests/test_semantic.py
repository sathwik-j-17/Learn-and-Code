import json
import math

import httpx
import pytest

from app.adapters.embeddings import GeminiEmbedder
from app.adapters.persistence import InMemoryEmbeddingStore
from app.application.embeddings import EmbedPending, SemanticSearch, VectorIndex, embedding_text
from app.application.search import LocalSearch, SearchFilters
from app.core.container import AppContainer
from app.domain.entities import RawItemRecord, utc_now
from app.domain.enums import ProcessingStatus, SourceType
from app.domain.errors import EmbeddingError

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
def semantic(container: AppContainer):
    embedder = FakeEmbedder()
    store = InMemoryEmbeddingStore(container.raw_items)
    index = VectorIndex(store, embedder.tag)
    container.embedder, container.embedding_store, container.vector_index = embedder, store, index
    return embedder, store, index


async def _seed(container: AppContainer) -> None:
    await container.raw_items.save(_item("a", "Qdrant", "An embedding store for retrieval."))
    await container.raw_items.save(_item("b", "Pasta night", "A cooking recipe."))
    await container.raw_items.save(
        _item("c", "Vector database internals", "How vector search works.")
    )


async def test_embed_pending_fills_the_backlog_newest_first_within_the_run_limit(
    container: AppContainer, semantic
):
    embedder, store, index = semantic
    await _seed(container)
    done = await EmbedPending(store, embedder, index, max_per_run=2).execute()
    assert done == 2
    assert len(await store.load(embedder.tag, 10)) == 2
    assert await EmbedPending(store, embedder, index, max_per_run=2).execute() == 1
    assert await EmbedPending(store, embedder, index, max_per_run=2).execute() == 0


async def test_embed_pending_never_raises_when_the_provider_is_down(container, semantic):
    embedder, store, index = semantic
    await _seed(container)
    embedder.fail = True
    assert await EmbedPending(store, embedder, index).execute() == 0


async def test_meaning_finds_a_post_with_no_shared_word(container: AppContainer, semantic):
    embedder, store, index = semantic
    await _seed(container)
    await EmbedPending(store, embedder, index).execute()
    search = LocalSearch(container.raw_items, SemanticSearch(embedder, index, min_similarity=0.5))

    keyword_only = await LocalSearch(container.raw_items).execute("vector database")
    assert [h.record.id for h in keyword_only.hits] == ["c"]

    result = await search.execute("vector database")
    by_id = {h.record.id: h for h in result.hits}
    assert result.hits[0].record.id == "c" and by_id["c"].via == "both"
    assert by_id["a"].via == "meaning" and by_id["a"].matched == []  # "embedding store"
    assert "b" not in by_id  # the cooking post is not close in meaning


async def test_filters_apply_to_meaning_results_too(container: AppContainer, semantic):
    embedder, store, index = semantic
    await _seed(container)
    await EmbedPending(store, embedder, index).execute()
    search = LocalSearch(container.raw_items, SemanticSearch(embedder, index, min_similarity=0.5))
    result = await search.execute(
        "vector database", filters=SearchFilters(source_types=frozenset({"github_search"}))
    )
    assert result.hits == []


async def test_a_failing_embedder_falls_back_to_keywords(container: AppContainer, semantic):
    embedder, store, index = semantic
    await _seed(container)
    await EmbedPending(store, embedder, index).execute()
    embedder.fail = True
    search = LocalSearch(container.raw_items, SemanticSearch(embedder, index))
    result = await search.execute("vector database")
    assert [h.record.id for h in result.hits] == ["c"]


async def test_query_vectors_are_cached(container: AppContainer, semantic):
    embedder, store, index = semantic
    await _seed(container)
    await EmbedPending(store, embedder, index).execute()
    sem = SemanticSearch(embedder, index, min_similarity=0.5)
    await sem.nearest("Vector  Database")
    await sem.nearest("vector database")
    assert embedder.query_calls == 1


async def test_search_endpoint_reports_how_a_result_matched(client, container, semantic):
    embedder, store, index = semantic
    await _seed(container)
    await EmbedPending(store, embedder, index).execute()
    container._semantic = SemanticSearch(embedder, index, min_similarity=0.5)
    body = (await client.get("/api/v1/search", params={"q": "vector database"})).json()
    assert {i["id"]: i["match_via"] for i in body["items"]} == {"c": "both", "a": "meaning"}


def test_embedding_text_uses_title_tldr_and_tags():
    item = _item("x", "Title here", "First sentence of the abstract. Second sentence.")
    item.tags = ["rag", "search"]
    text = embedding_text(item)
    assert text.startswith("Title here\nFirst sentence of the abstract.")
    assert text.endswith("rag search")


def _gemini(handler, **kwargs) -> GeminiEmbedder:
    return GeminiEmbedder(
        "secret-key", dimensions=3, transport=httpx.MockTransport(handler), **kwargs
    )


async def test_gemini_embedder_sends_task_types_and_normalises():
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        seen.append((request.url.path, request.headers["x-goog-api-key"], body))
        n = len(json.loads(request.content)["requests"])
        return httpx.Response(200, json={"embeddings": [{"values": [3.0, 0.0, 4.0]}] * n})

    embedder = _gemini(handler)
    docs = await embedder.embed_documents(["a", "b"])
    query = await embedder.embed_query("q")
    assert docs[0] == pytest.approx([0.6, 0.0, 0.8]) and query == pytest.approx([0.6, 0.0, 0.8])
    path, key, body = seen[0]
    assert path.endswith("/models/gemini-embedding-001:batchEmbedContents")
    assert key == "secret-key"
    assert body["requests"][0]["taskType"] == "RETRIEVAL_DOCUMENT"
    assert body["requests"][0]["outputDimensionality"] == 3
    assert seen[1][2]["requests"][0]["taskType"] == "RETRIEVAL_QUERY"
    assert embedder.tag == "gemini-embedding-001:3"


async def test_gemini_embedder_enforces_the_daily_cap_and_reports_errors_without_the_key():
    calls = []

    def ok(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        n = len(json.loads(request.content)["requests"])
        return httpx.Response(200, json={"embeddings": [{"values": [1.0, 0.0, 0.0]}] * n})

    capped = _gemini(ok, daily_cap=2)
    await capped.embed_documents(["a", "b"])
    with pytest.raises(EmbeddingError, match="daily"):
        await capped.embed_query("c")
    assert len(calls) == 1 and await capped.used_today() == 2

    def limited(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json={"error": "quota"})

    with pytest.raises(EmbeddingError) as err:
        await _gemini(limited).embed_query("x")
    assert "429" in str(err.value) and "secret-key" not in str(err.value)

    def wrong_shape(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"embeddings": [{"values": [1.0]}]})

    with pytest.raises(EmbeddingError, match="shape"):
        await _gemini(wrong_shape).embed_query("x")


async def test_gemini_failed_call_does_not_count_against_the_daily_cap():
    def limited(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json={"error": "quota"})

    embedder = _gemini(limited, daily_cap=1)
    with pytest.raises(EmbeddingError):
        await embedder.embed_query("x")
    assert await embedder.used_today() == 0


def test_embeddings_are_off_without_a_key_or_when_disabled():
    from app.core.container import build_embeddings
    from app.core.settings import Settings

    assert build_embeddings(Settings(gemini_api_key="")) == (None, None, None)
    assert build_embeddings(Settings(gemini_api_key="k", embeddings_enabled=False)) == (
        None,
        None,
        None,
    )
    embedder, store, index = build_embeddings(Settings(gemini_api_key="k"))
    assert embedder.tag == "gemini-embedding-001:256" and store is not None and index is not None


async def test_a_pipeline_run_embeds_new_items_and_search_still_works_without_an_embedder(
    container: AppContainer, semantic
):
    embedder, store, _ = semantic
    result = await container.run_ingest_exclusive("api", force=True)
    assert result.total_created > 0
    assert len(await store.load(embedder.tag, 100)) == result.total_created
    container.embedder = container.embedding_store = container.vector_index = None
    assert container.semantic_search() is None
    await container.local_search().execute("agents")  # keyword only, no error


async def test_at_most_eight_results_come_from_meaning_alone(container: AppContainer, semantic):
    embedder, store, index = semantic
    for n in range(12):
        await container.raw_items.save(
            _item(f"v{n}", f"Notes {n}", "A vector store, with a database.")
        )
    await EmbedPending(store, embedder, index).execute()
    search = LocalSearch(container.raw_items, SemanticSearch(embedder, index, min_similarity=0.5))
    result = await search.execute("embedding store", limit=50)
    assert [h.via for h in result.hits].count("meaning") <= 8
