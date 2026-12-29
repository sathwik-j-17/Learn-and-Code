from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from httpx import ASGITransport, AsyncClient

from app.adapters.llm import MockLlmClient
from app.adapters.persistence import (
    InMemoryBookmarkRepository,
    InMemoryChatThreadRepository,
    InMemoryChatTurnRepository,
    InMemoryDiscoveryRepository,
    InMemoryFeedbackRepository,
    InMemoryRawItemRepository,
    InMemoryRefreshTokenRepository,
    InMemoryUserRepository,
)
from app.adapters.ranking import CompositeRanker
from app.api.v1.ask import router as ask_router
from app.api.v1.auth import router as auth_router
from app.api.v1.chat import router as chat_router
from app.api.v1.me import router as me_router
from app.api.v1.routes import router
from app.core.container import AppContainer
from app.core.settings import Settings
from tests.collectors import build_stub_collectors


class IsolatedSettings(Settings):
    """Unit-test settings: field defaults plus kwargs. Ignores process env and .env."""

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[Settings],
        init_settings: Any,
        env_settings: Any,
        dotenv_settings: Any,
        file_secret_settings: Any,
    ) -> tuple[Any, ...]:
        del settings_cls, env_settings, dotenv_settings, file_secret_settings
        return (init_settings,)


@pytest.fixture
def settings() -> Settings:
    return IsolatedSettings(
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
        chat_thread_store=InMemoryChatThreadRepository(),
        chat_turn_store=InMemoryChatTurnRepository(),
        bookmark_store=InMemoryBookmarkRepository(),
        feedback_store=InMemoryFeedbackRepository(),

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
    application.include_router(chat_router)
    application.include_router(ask_router)
    application.include_router(me_router)
    application.include_router(auth_router)
    application.state.container = container
    return application


@pytest.fixture
async def client(app: FastAPI):
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


AUTH_HEADERS = {"Origin": "http://test"}


@pytest.fixture
async def auth_client(client: AsyncClient):
    """Register a reader and keep the session cookies on the shared test client."""
    registered = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "reader@example.com",
            "password": "long-enough-password",
            "display_name": "Reader",
        },
        headers=AUTH_HEADERS,
    )
    assert registered.status_code == 200, registered.text
    yield client
