import pytest
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from httpx import ASGITransport, AsyncClient

from app.adapters.collectors import build_stub_collectors
from app.adapters.llm import MockLlmClient
from app.adapters.persistence import (
    InMemoryDiscoveryRepository,
    InMemoryRawItemRepository,
    InMemoryRefreshTokenRepository,
    InMemoryUserRepository,
)
from app.adapters.ranking import CompositeRanker
from app.api.v1.auth import router as auth_router
from app.api.v1.routes import router
from app.core.container import AppContainer
from app.core.settings import Settings


@pytest.fixture
def settings() -> Settings:
    return Settings(
        use_mock_llm=True,
        llm_provider="mock",
        mongodb_uri="mongodb://localhost:27017",
        # Keep ops endpoints open in unit tests even if .env has PIPELINE_TOKEN.
        pipeline_token="",
        cors_origins="http://test,http://localhost:5173",
        session_cookie_secure=False,
        auth_rate_limit_per_minute=100,
        jwt_secret="test-jwt-secret-value-for-unit-tests",
    )


@pytest.fixture
def container(settings: Settings) -> AppContainer:
    return AppContainer(
        settings=settings,
        collectors=build_stub_collectors(),
        raw_items=InMemoryRawItemRepository(),
        discoveries=InMemoryDiscoveryRepository(),
        users=InMemoryUserRepository(),
        refresh_tokens=InMemoryRefreshTokenRepository(),

        llm=MockLlmClient(),
        ranker=CompositeRanker(),
    )


@pytest.fixture
def app(container: AppContainer) -> FastAPI:
    application = FastAPI(title="AI Knowledge Radar Test")
    application.add_middleware(
        CORSMiddleware,
        allow_origins=container.settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    application.include_router(router)
    application.include_router(auth_router)
    application.state.container = container
    return application


@pytest.fixture
async def client(app: FastAPI):
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac
