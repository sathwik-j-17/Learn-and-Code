import pytest
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from httpx import ASGITransport, AsyncClient

from app.adapters.collectors import build_stub_collectors
from app.adapters.llm import MockLlmClient
from app.adapters.persistence import InMemoryDiscoveryRepository, InMemoryRawItemRepository
from app.adapters.ranking import CompositeRanker
from app.api.v1.routes import router
from app.core.container import AppContainer
from app.core.settings import Settings


@pytest.fixture
def settings() -> Settings:
    return Settings(
        use_mock_llm=True,
        llm_provider="mock",
        mongodb_uri="mongodb://localhost:27017",
    )


@pytest.fixture
def container(settings: Settings) -> AppContainer:
    return AppContainer(
        settings=settings,
        collectors=build_stub_collectors(),
        raw_items=InMemoryRawItemRepository(),
        discoveries=InMemoryDiscoveryRepository(),
        llm=MockLlmClient(),
        ranker=CompositeRanker(),
    )


@pytest.fixture
def app(container: AppContainer) -> FastAPI:
    application = FastAPI(title="AI Knowledge Radar Test")
    application.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )
    application.include_router(router)
    application.state.container = container
    return application


@pytest.fixture
async def client(app: FastAPI):
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac
