import asyncio
import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pymongo.errors import PyMongoError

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
    if not settings.pipeline_token:
        if os.environ.get("RENDER") or os.environ.get("RENDER_SERVICE_ID"):
            logger.error(
                "PIPELINE_TOKEN is not set on Render: POST /api/v1/pipeline/run and "
                "GET /api/v1/ops/* are closed until the token is configured."
            )
        else:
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
        try:
            await asyncio.wait_for(
                asyncio.to_thread(app.state.scheduler.shutdown, True), timeout=15
            )
        except TimeoutError:
            logger.warning("scheduler shutdown timed out; forcing stop")
            app.state.scheduler.shutdown(wait=False)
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

    @app.exception_handler(PyMongoError)
    async def mongo_unavailable(_request: Request, exc: PyMongoError) -> JSONResponse:
        logger.warning("MongoDB error: %s", type(exc).__name__)
        return JSONResponse(status_code=503, content={"detail": "Database unavailable"})
    # Registered last so it can never shadow an API route.
    if mount_frontend(app, resolve_dist_dir(settings.frontend_dist_dir)):
        logger.info("Serving frontend from %s", resolve_dist_dir(settings.frontend_dist_dir))
    return app


app = create_app()
