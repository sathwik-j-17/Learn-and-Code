"""Serve the built React app (Vite ``dist``) from the API process.

One deployable unit: the same origin serves ``/`` (the SPA) and ``/api/...``. The SPA
fallback returns ``index.html`` for any other GET path so client-side routes survive a
refresh or a shared link. API, docs and health paths are reserved and never fall back.
"""

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

# Paths owned by the API. An unknown path below one of these is a real 404, not the SPA.
RESERVED_PREFIXES = ("api", "ops", "docs", "redoc", "openapi.json", "health", "ready")

_NO_CACHE = {"Cache-Control": "no-cache"}
_IMMUTABLE = "public, max-age=31536000, immutable"


class _HashedAssets(StaticFiles):
    """Vite fingerprints files in /assets, so they are safe to cache forever."""

    async def get_response(self, path, scope):  # noqa: ANN001, ANN201
        response = await super().get_response(path, scope)
        if response.status_code == 200:
            response.headers["Cache-Control"] = _IMMUTABLE
        return response


def resolve_dist_dir(configured: str) -> Path | None:
    """Configured dir, else <repo>/frontend/dist. None when there is no built frontend."""
    if configured:
        candidate = Path(configured).expanduser().resolve()
    else:
        # backend/app/core/static.py -> repo root is three levels above backend/
        candidate = Path(__file__).resolve().parents[3] / "frontend" / "dist"
    return candidate if (candidate / "index.html").is_file() else None


def _is_reserved(path: str) -> bool:
    first = path.strip("/").split("/", 1)[0]
    return first in RESERVED_PREFIXES


def mount_frontend(app: FastAPI, dist_dir: Path | None) -> bool:
    """Attach asset serving and the SPA fallback. Returns False when there is no dist."""
    if dist_dir is None:
        return False

    dist_dir = dist_dir.resolve()
    index = dist_dir / "index.html"
    assets = dist_dir / "assets"
    if assets.is_dir():
        app.mount("/assets", _HashedAssets(directory=assets), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    async def spa(full_path: str) -> FileResponse:
        if _is_reserved(full_path):
            raise HTTPException(status_code=404, detail="Not Found")
        # Top-level static files (favicon, robots.txt, ...) copied from frontend/public.
        candidate = (dist_dir / full_path).resolve()
        if full_path and candidate.is_file() and candidate.is_relative_to(dist_dir):
            return FileResponse(candidate)
        if full_path and Path(full_path).suffix and not full_path.endswith("/"):
            # A missing file with an extension is a broken link, not a client route.
            raise HTTPException(status_code=404, detail="Not Found")
        return FileResponse(index, headers=_NO_CACHE)

    return True
