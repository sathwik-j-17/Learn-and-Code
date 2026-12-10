import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.routes import router
from app.core.container import build_container
from app.core.database import init_db
from app.core.logging import configure_logging
from app.core.scheduler import build_scheduler
from app.core.settings import get_settings

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    configure_logging(settings)
    app.state.mongo_client = await init_db(settings)
    app.state.container = build_container(settings)
    app.state.scheduler = None
    if not settings.pipeline_token:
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
    await app.state.mongo_client.close()


def create_app() -> FastAPI:
    app = FastAPI(
        title="AI Knowledge Radar",
        description="Discovery feed API for Generative AI developments",
        version="0.2.0",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:3000",
            "http://127.0.0.1:3000",
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(router)
    return app


app = create_app()
