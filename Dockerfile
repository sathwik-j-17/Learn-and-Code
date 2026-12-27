# syntax=docker/dockerfile:1
# One image, one service: FastAPI serves the API and the built React app.
# Build:  docker build -t ai-knowledge-radar .
# Run:    docker run -p 8000:8000 -e MONGODB_URI=... ai-knowledge-radar

# ---- Stage 1: build the frontend (Vite -> dist) ----
# Node 22 matches CI; Vite 8 needs Node ^20.19 or >=22.12.
FROM node:22-slim AS frontend
WORKDIR /build/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
# No VITE_API_URL: a production build calls the API on the same origin.
RUN npm run build

# ---- Stage 2: backend runtime ----
FROM python:3.12-slim AS runtime
COPY --from=ghcr.io/astral-sh/uv:0.8 /uv /usr/local/bin/uv

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH="/opt/venv/bin:$PATH" \
    FRONTEND_DIST_DIR=/app/frontend-dist

WORKDIR /app/backend

# Dependencies first so code changes do not invalidate this layer.
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev

COPY backend/app ./app
COPY --from=frontend /build/frontend/dist /app/frontend-dist

RUN useradd --system --uid 10001 --no-create-home app
USER app

EXPOSE 8000
# Render (and most PaaS) inject $PORT; default 8000 for local `docker run`.
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --app-dir . --proxy-headers --forwarded-allow-ips '*'"]
