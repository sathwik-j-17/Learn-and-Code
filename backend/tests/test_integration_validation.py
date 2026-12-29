from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
from qdrant_client import AsyncQdrantClient

from app.adapters.embeddings.gateway import GatewayEmbedder
from app.adapters.llm.gateway_errors import GatewayCreditsExhausted
from app.adapters.llm.openai_compatible import OpenAICompatibleLlmClient
from app.index_worker import process_one
from scripts.check_qdrant import run
from tests.conftest import IsolatedSettings


async def test_probe_never_touches_configured_collections():
    db = AsyncQdrantClient(":memory:")
    try:
        await run(IsolatedSettings(embedding_dimensions=8), db)
        assert not (await db.get_collections()).collections
    finally:
        await db.close()


@pytest.mark.parametrize("code", ["credit_balance_exhausted", "insufficient_quota"])
async def test_no_retries_on_exhausted_credit(code):
    calls = []

    def handler(request):
        calls.append(request.url.path)
        return httpx.Response(429, json={"error": {"code": code}})

    transport = httpx.MockTransport(handler)
    root = "https://gateway.test/openai/v1"
    settings = IsolatedSettings(ai_gateway_base_url=root, ai_gateway_api_key="dummy")
    client = OpenAICompatibleLlmClient(
        name="test",
        base_url=root,
        api_key="dummy",
        model="example",
        transport=transport,
        max_retries=3,
    )
    with pytest.raises(GatewayCreditsExhausted):
        await client.chat("test", [])
    with pytest.raises(GatewayCreditsExhausted):
        await GatewayEmbedder(settings, transport).embed_query("test")
    assert calls == ["/openai/v1/chat/completions", "/openai/v1/embeddings"]


async def test_worker_releases_lease_without_charging_item_retry(monkeypatch):
    collection = AsyncMock()
    collection.find_one_and_update.return_value = {"_id": "example"}
    monkeypatch.setattr("app.index_worker.RawItemDocument", SimpleNamespace(model_validate=dict))
    monkeypatch.setattr("app.index_worker.raw_doc_to_entity", lambda doc: doc)
    index = SimpleNamespace(tag="pilot", index=AsyncMock(side_effect=GatewayCreditsExhausted))
    with pytest.raises(GatewayCreditsExhausted):
        await process_one(collection, index)
    owner, change = collection.update_one.await_args.args
    assert owner["index_lease"]
    assert set(change) == {"$unset"}
    assert set(change["$unset"]) == {"index_after", "index_lease"}
