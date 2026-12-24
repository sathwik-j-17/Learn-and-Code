import pytest
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from httpx import AsyncClient
from pymongo.errors import PyMongoError, ServerSelectionTimeoutError

from app.adapters.persistence.memory import InMemoryRawItemRepository
from app.adapters.persistence.mongo import _parse_object_id
from app.application.ingest import store_item
from app.core.container import AppContainer
from app.domain.entities import CollectedItem
from app.domain.enums import SourceType
from app.domain.errors import DuplicateItemError
from app.main import create_app


def _item(url: str = "https://example.com/race") -> CollectedItem:
    return CollectedItem(
        source_name="Hacker News",
        source_type=SourceType.HACKER_NEWS,
        title="Race condition item",
        url=url,
        extracted_content="A story about LLM agents.",
    )


class _RacingRepo(InMemoryRawItemRepository):
    def __init__(self) -> None:
        super().__init__()
        self._raced = False

    async def save(self, item):  # noqa: ANN001
        if not self._raced:
            self._raced = True
            await super().save(item)
            raise DuplicateItemError("simulated unique index race")
        return await super().save(item)


@pytest.mark.asyncio
async def test_store_item_rereads_after_duplicate_key():
    repo = _RacingRepo()
    record, created = await store_item(repo, _item())
    assert created is False
    assert record.title == "Race condition item"
    assert len(await repo.list_recent(10)) == 1


def test_parse_object_id_rejects_invalid_ids_only():
    assert _parse_object_id("not-an-object-id") is None
    assert _parse_object_id("") is None


@pytest.mark.asyncio
async def test_health_reports_unknown_mongo_without_client(client: AsyncClient):
    body = (await client.get("/health")).json()
    assert body["status"] == "ok"
    assert body["mongo"] == "unknown"
    ready = await client.get("/ready")
    assert ready.status_code == 200
    assert ready.json()["mongo"] == "unknown"


@pytest.mark.asyncio
async def test_health_degraded_and_ready_503_when_mongo_ping_fails(client: AsyncClient):
    class _Dead:
        class admin:
            @staticmethod
            async def command(_name: str):
                raise ServerSelectionTimeoutError("no mongo")

    client._transport.app.state.mongo_client = _Dead()  # type: ignore[attr-defined]
    health = await client.get("/health")
    assert health.status_code == 200
    assert health.json()["status"] == "degraded"
    assert health.json()["mongo"] == "error"
    ready = await client.get("/ready")
    assert ready.status_code == 503


@pytest.mark.asyncio
async def test_mongo_errors_become_503(container: AppContainer):
    app = FastAPI()
    app.state.container = container

    @app.exception_handler(PyMongoError)
    async def mongo_unavailable(_request: Request, _exc: PyMongoError) -> JSONResponse:
        return JSONResponse(status_code=503, content={"detail": "Database unavailable"})

    @app.get("/boom")
    async def boom():
        raise ServerSelectionTimeoutError("mongo down")

    from httpx import ASGITransport

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        response = await ac.get("/boom")
    assert response.status_code == 503
    assert response.json()["detail"] == "Database unavailable"
    # Production app registers the same handler.
    assert PyMongoError in create_app().exception_handlers
