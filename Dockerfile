# syntax=docker/dockerfile:1

ARG PYTHON_VERSION=3.12
ARG UV_VERSION=0.13.5

FROM ghcr.io/astral-sh/uv:${UV_VERSION} AS uv

# Build the compiled React application.
FROM node:22-alpine3.21 AS frontend-builder
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN --mount=type=cache,target=/root/.npm npm ci
COPY frontend/index.html frontend/vite.config.js ./
COPY frontend/src ./src
RUN npm run build

# Resolve and install the locked Python environment separately from source
# so dependency changes and application code changes invalidate different layers.
FROM python:${PYTHON_VERSION}-slim-bookworm AS python-builder
ARG UV_VERSION
COPY --from=uv /uv /uvx /bin/
ENV UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=0 \
    UV_PROJECT_ENVIRONMENT=/app/.venv
WORKDIR /app

COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --no-install-project --no-editable

COPY pyproject.toml README.md uv.lock ./
COPY api ./api
COPY graph ./graph
COPY Models ./Models
COPY prompts ./prompts
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --no-editable

# Development-only target. It intentionally includes dev dependencies and uv.
FROM python-builder AS development
COPY --from=uv /uv /uvx /bin/
WORKDIR /app
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked

# Minimal production runtime. No Node.js, npm, uv, build tools, or dev dependencies.
FROM python:${PYTHON_VERSION}-slim-bookworm AS runtime

ARG APP_UID=10001
ARG APP_GID=10001

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONPATH=/app \
    PATH=/app/.venv/bin:${PATH} \
    HOST=0.0.0.0 \
    PORT=8000 \
    CHECKPOINT_DB=/app/data/checkpoints.sqlite \
    LLM_CACHE_DB=/app/data/llm_cache.sqlite

WORKDIR /app

RUN groupadd --gid "${APP_GID}" appgroup \
    && useradd --uid "${APP_UID}" --gid "${APP_GID}" --no-create-home --shell /usr/sbin/nologin app \
    && mkdir -p /app/data \
    && chown "${APP_UID}:${APP_GID}" /app/data \
    && chmod 750 /app/data

COPY --from=python-builder --chown=root:root /app/.venv /app/.venv
COPY --chown=root:root api ./api
COPY --chown=root:root graph ./graph
COPY --chown=root:root Models ./Models
COPY --chown=root:root prompts ./prompts
COPY --from=frontend-builder --chown=root:root /app/frontend/dist ./frontend/dist

USER ${APP_UID}:${APP_GID}
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=2).read()" >/dev/null 2>&1 || exit 1

CMD ["python", "-m", "uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000", "--timeout-graceful-shutdown", "30"]