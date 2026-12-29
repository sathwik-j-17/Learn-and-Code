import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.ask import router as ask_router
from app.api.v1.auth import router as auth_router
from app.api.v1.chat import router as chat_router
from app.api.v1.me import router as me_router
from app.api.v1.routes import router
from app.core.container import build_container
from app.core.database import init_db
from app.core.logging import configure_logging
from app.core.scheduler import build_scheduler
from app.core.settings import get_settings
from app.core.static import mount_frontend, resolve_dist_dir

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    configure_logging(settings)
    app.state.mongo_client = await init_db(settings)
    app.state.container = build_container(settings)
    app.state.scheduler = None
    if not settings.pipeline_token and not settings.is_production:
        logger.warning(
            "PIPELINE_TOKEN is not set: POST /api/v1/pipeline/run is open. "
            "Set it outside local development."
        )
    if settings.scheduler_enabled:
        app.state.scheduler = build_scheduler(app.state.container)
        app.state.scheduler.start()
        logger.info("Ingest scheduler started every %d min", settings.ingest_interval_minutes)
    yield
    if app.state.scheduler is not None:
        app.state.scheduler.shutdown(wait=False)
    if app.state.container.vector_index:
        await app.state.container.vector_index.db.close()
    await app.state.mongo_client.close()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="AI Knowledge Radar",
        description="Discovery feed API for Generative AI developments",
        version="0.2.0",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(router)
    app.include_router(chat_router)
    app.include_router(ask_router)
    app.include_router(me_router)
    app.include_router(auth_router)
    # Registered last so it can never shadow an API route.
    if mount_frontend(app, resolve_dist_dir(settings.frontend_dist_dir)):
        logger.info("Serving frontend from %s", resolve_dist_dir(settings.frontend_dist_dir))
    return app


app = create_app()
