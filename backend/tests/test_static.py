from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.settings import Settings, get_settings
from app.core.static import mount_frontend, resolve_dist_dir
from app.main import create_app

INDEX_HTML = "<!doctype html><html><body><div id='root'></div></body></html>"


@pytest.fixture
def dist(tmp_path: Path) -> Path:
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text(INDEX_HTML)
    (tmp_path / "assets" / "app-abc123.js").write_text("console.log('hi')")
    (tmp_path / "favicon.svg").write_text("<svg/>")
    return tmp_path


@pytest.fixture
def served_app(app, dist: Path):
    """The test app (API router + container) plus the SPA mount, as in production."""
    assert mount_frontend(app, resolve_dist_dir(str(dist)))
    return app


@pytest.fixture
async def web(served_app):
    async with AsyncClient(transport=ASGITransport(app=served_app), base_url="http://test") as ac:
        yield ac


async def test_root_serves_index(web: AsyncClient):
    response = await web.get("/")
    assert response.status_code == 200
    assert "id='root'" in response.text
    assert response.headers["cache-control"] == "no-cache"


async def test_spa_route_falls_back_to_index(web: AsyncClient):
    response = await web.get("/items/abc123")
    assert response.status_code == 200
    assert "id='root'" in response.text


async def test_assets_are_served_and_cached(web: AsyncClient):
    response = await web.get("/assets/app-abc123.js")
    assert response.status_code == 200
    assert "immutable" in response.headers["cache-control"]
    assert (await web.get("/assets/missing.js")).status_code == 404


async def test_public_files_served_from_dist_root(web: AsyncClient):
    response = await web.get("/favicon.svg")
    assert response.status_code == 200
    assert response.text == "<svg/>"
    assert (await web.get("/nope.png")).status_code == 404  # missing file, not a client route


async def test_path_traversal_is_blocked(web: AsyncClient, dist: Path):
    (dist.parent / "secret.txt").write_text("secret")
    response = await web.get("/..%2fsecret.txt")
    assert "secret" not in response.text


async def test_api_routes_are_not_shadowed(web: AsyncClient):
    health = await web.get("/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    feed = await web.get("/api/v1/feed")
    assert feed.status_code == 401
    assert feed.json() == {"detail": "Not authenticated"}


async def test_unknown_api_paths_404_instead_of_spa(web: AsyncClient):
    for path in ("/api/v1/nope", "/api", "/ops/x", "/docs/x", "/health/x"):
        response = await web.get(path)
        assert response.status_code == 404, path
        assert "root" not in response.text, path


def test_no_dist_means_no_mount(app, tmp_path: Path):
    assert resolve_dist_dir(str(tmp_path)) is None  # no index.html in there
    assert mount_frontend(app, None) is False


async def test_create_app_serves_frontend_from_env(monkeypatch, dist: Path):
    monkeypatch.setenv("FRONTEND_DIST_DIR", str(dist))
    get_settings.cache_clear()
    try:
        application = create_app()
    finally:
        get_settings.cache_clear()
    async with AsyncClient(transport=ASGITransport(app=application), base_url="http://t") as ac:
        assert "id='root'" in (await ac.get("/some/client/route")).text
        docs = await ac.get("/docs")
        assert docs.status_code == 200 and "swagger" in docs.text.lower()
        assert (await ac.get("/openapi.json")).status_code == 200


# --- CORS configuration ---


def test_cors_origin_list_parsing():
    s = Settings(cors_origins=" https://a.example.com/ ,https://b.example.com,, ")
    assert s.cors_origin_list == ["https://a.example.com", "https://b.example.com"]


def test_cors_defaults_keep_localhost_dev_origins():
    origins = Settings().cors_origin_list
    assert "http://localhost:5173" in origins
    assert "http://127.0.0.1:5173" in origins


async def test_cors_origins_come_from_env(monkeypatch):
    monkeypatch.setenv("CORS_ORIGINS", "https://radar.example.com")
    monkeypatch.setenv("FRONTEND_DIST_DIR", "")
    get_settings.cache_clear()
    try:
        application = create_app()
    finally:
        get_settings.cache_clear()
    async with AsyncClient(transport=ASGITransport(app=application), base_url="http://t") as ac:
        allowed = await ac.options(
            "/health",
            headers={
                "Origin": "https://radar.example.com",
                "Access-Control-Request-Method": "GET",
            },
        )
        assert allowed.headers.get("access-control-allow-origin") == "https://radar.example.com"
        denied = await ac.options(
            "/health",
            headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET"},
        )
        assert "access-control-allow-origin" not in denied.headers


