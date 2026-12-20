# Docker infrastructure

This project is a multi-stage Docker application: Vite builds the React UI, uv creates a locked Python environment, and a minimal Python image runs FastAPI and Uvicorn. The SQLite checkpoint and cache databases use a named volume.

## Architecture

```mermaid
flowchart LR
    H[Host port 8080] --> C[Container port 8000]
    subgraph Container
        U[Uvicorn] --> F[FastAPI]
        F --> G[LangGraph]
        G --> CP[(checkpoints.sqlite)]
        G --> Cache[(llm_cache.sqlite)]
        F --> React[Compiled React assets]
    end
    CP --> V[(triage-data volume)]
    Cache --> V
```

```mermaid
flowchart TD
    A[Node frontend-builder] --> B[npm ci]
    B --> C[npm run build]
    D[python-builder] --> E[uv sync locked production dependencies]
    E --> F[uv sync locked application]
    C --> R[Runtime stage]
    F --> R
    R --> I[Minimal non-root image]
```

## Dockerfile

### Frontend builder

`FROM node:22-alpine3.21 AS frontend-builder` creates an isolated build environment. The Node image is maintained and Alpine keeps the temporary build stage small, although the base package manager is not present in the runtime image.

Package manifests are copied before source files. This allows Docker to reuse the npm layer when only application code changes. `npm ci` uses the lockfile instead of resolving a different dependency set. `RUN --mount=type=cache,target=/root/.npm` caches the npm download cache with BuildKit; it is separate from image layers and does not remain in the production image.

The result is `/app/frontend/dist`. It is the only frontend artifact copied into the runtime stage.

### Python builder

`FROM python:3.12-slim-bookworm AS python-builder` provides CPython and the standard build environment. The official uv binary is copied from `ghcr.io/astral-sh/uv:0.13.5`, pinning the package manager used by both dependency resolution and installation.

The lockfile workflow uses:

- `--locked`: fail rather than updating the lockfile.
- `--no-dev`: omit pytest, coverage, Ruff, and other development packages.
- `--no-install-project`: install third-party dependencies before copying application source.
- `--no-editable`: install the project in a non-editable form for an immutable image.
- `UV_LINK_MODE=copy`: copy packages into the virtual environment for compatibility with copying the environment between stages.
- `UV_PYTHON_DOWNLOADS=0`: do not let uv download another interpreter; the stage already has Python 3.12.

Dependencies are installed before application source. This preserves cache reuse when [Models](../Models) or [api](../api) changes. BuildKit cache mounts cache uv downloads without adding them to an image layer.

### Runtime

The runtime starts from a fresh Python slim image. It copies only `.venv`, the Python packages, API code, graph code, models, prompts, and compiled frontend assets. uv, Node.js, npm, package build tools, tests, and development dependencies are absent.

`COPY --chown=root:root` makes application files owned and writable only by root. The runtime user only needs to write `/app/data` and `/tmp`. The image creates a dedicated UID/GID `10001`.

Dockerfile instructions used here:

- `WORKDIR` sets the working directory and creates it when needed.
- `COPY` adds build context files or artifacts from previous stages.
- `COPY --from` copies a stage output.
- `COPY --chown` sets ownership without granting general write permission.
- `RUN` executes build commands and creates image layers.
- `RUN --mount=type=cache` attaches BuildKit cache storage.
- `ENV` sets runtime configuration baked as an image default. It is not a secret mechanism.
- `ARG` supplies build-time values only; build values must not contain secrets.
- `USER` changes process identity. It does not make build instructions non-root.
- `EXPOSE` documents port 8000; it does not publish it.
- `HEALTHCHECK` defines container health; Compose healthcheck values override or supersede it.
- `CMD` uses exec-form Uvicorn without a shell and enables Docker signal forwarding.

## Compose production

[compose.yaml](../compose.yaml) publishes `127.0.0.1:8080` on the host to container port `8000`. Loopback-only host binding is a safe default for local use; a reverse proxy or cloud load balancer would publish the public listener.

The service uses:

- `restart: unless-stopped` for automatic recovery.
- `stop_grace_period: 35s` and Uvicorn's 30-second graceful shutdown window.
- `init: true` for proper PID 1 signal handling.
- `read_only: true` so application files and system paths cannot be modified.
- `tmpfs: /tmp` for temporary writable storage.
- `cap_drop: [ALL]` and `no-new-privileges:true`.
- CPU and memory limits to protect the host.
- JSON log rotation to prevent unbounded local logs.
- A health check that only requests `/healthz`; it does not call OpenAI.

The container root is not made writable. SQLite is intentionally stored below `/app/data`, which is backed by `triage-data`.

### Persistent storage

Named volumes survive container recreation and retain SQLite state:

- LangGraph checkpoints
- Paused human review states
- LLM cache responses

The volume is not deleted by `docker compose down`. `docker compose down -v` does delete it and should not be used unless the data is intentionally disposable.

Named volumes are managed by Docker and are the production default. Bind mounts are direct host paths and are useful for source code or explicit backups, but host UID/GID ownership can differ. A new volume is initialized from `/app/data` ownership, while an older volume can retain previous ownership. If it contains data owned by a different UID, stop the service and repair ownership in a short-lived container using that application's UID/GID rather than using `chmod 777`.

## Development

[compose.dev.yaml](../compose.dev.yaml) uses the `development` Docker target, source bind mounts, the uv environment, and Uvicorn reload. It also keeps dev data in a separate named volume.

For the React Vite server separately:

```bash
cd frontend
npm ci
npm run dev
```

The Vite server runs on port 5173 and proxies API calls to FastAPI on 8000.

## Environment variables and secrets

Create `.env` from `.env.example` locally:

```bash
cp .env.example .env
```

Set a real key in `.env`. `.env` is excluded from Git and Docker context. Compose `.env` interpolation supplies `OPENAI_API_KEY` to the container at runtime.

- Dockerfile `ARG`: build-time input, never for secrets.
- Dockerfile `ENV`: baked default, not a runtime secret mechanism.
- `docker run -e`: direct secret or configuration injection.
- `--env-file`: loads environment variables for one container command.
- Compose `environment`: explicit runtime values and optional interpolation.
- Compose `env_file`: loads values from a file as container environment.
- Docker secrets: suitable for mounted secret files in orchestrators that support the feature. This single-service Compose app does not need it.
- External secrets managers: appropriate for managed deployments and are preferred to local `.env` files at scale.

No secret is passed in a Docker build argument or copied into an image layer.

## Health and shutdown

`GET /healthz` is liveness-only: it reports that FastAPI is accepting requests and does not call OpenAI or expose database contents. Docker Uvicorn receives 30 seconds to finish requests during shutdown.

SQLite connections close during the FastAPI lifespan. Existing in-flight synchronous requests should receive the graceful shutdown window. Liveness, readiness, and startup checks are separate concepts:

- Liveness asks whether the process should be restarted.
- Readiness asks whether it can serve traffic.
- Startup gives the process time before health failures count.

This app's healthcheck is liveness only, while the start period prevents immediate early failures.

## Commands

Build and start production:

```bash
docker compose build
docker compose up -d
docker compose ps
```

Start development:

```bash
docker compose -f compose.yaml -f compose.dev.yaml up --build
```

Stop without deleting data:

```bash
docker compose down
```

Inspect:

```bash
docker compose logs --tail=100 api
docker compose exec api sh
docker compose exec api python -c "import os; print(os.getuid())"
docker compose exec api python -c "import sqlite3; print(sqlite3.sqlite_version)"
docker inspect bug-triage-api-1
docker compose images
docker volume ls
docker volume inspect bug-triage_triage-data
docker image ls bug-triage
docker history bug-triage:1.0.0
docker buildx imagetools inspect bug-triage:1.0.0
```

Run tests locally:

```bash
uv run pytest
```

Export or back up the named volume requires a deliberate backup process. Do not copy active SQLite files as a replacement for SQLite-aware backup tooling.

## Troubleshooting

### Port already allocated

Another process is using 8080 or 8000. Change the host side in `compose.yaml`, for example `127.0.0.1:8081:8000`, or stop the conflicting process.

### ModuleNotFoundError

Confirm the image command is importing `api.main:app`, that source directories were copied, and that `/app/.venv/bin/python` is in `PATH`. Inspect `docker compose exec api python -c "import api.main"`.

### Permission denied

Check volume ownership with `docker compose exec api id` and `ls -la /app/data`. Named volumes can retain old UID/GID ownership. Repair the volume with a targeted temporary container or recreate it only if loss is acceptable.

### SQLite unable to open database

Verify `CHECKPOINT_DB` and `LLM_CACHE_DB`, `/app/data` volume ownership, read-only root compatibility, and available disk or memory. Both databases need directory write access for journal/WAL files.

### Missing environment variables

Create `.env`, set `OPENAI_API_KEY`, and rerun `docker compose config`. Compose prints resolved variables and configuration.

### Unhealthy container

Run `docker compose logs api`, `docker compose exec api python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8000/healthz').status)"`, and inspect restart and resource state. Confirm `/healthz` was included after API route registration.

### Container exits immediately

Inspect `docker compose ps -a` and logs. A bad key is not a container-exit failure, but missing required configuration or an invalid database path can be.

### Out-of-memory termination

Use `docker inspect` to inspect `OOMKilled`, lower concurrency or increase the Compose memory limit. `mem_limit` is a cgroup limit, not a target JVM-style heap setting.

### ARM64 versus AMD64

Use the platform-independent slim/Alpine tags for local builds, and add `--platform=linux/amd64` only when validating a deployment artifact for AMD64. For the strongest repeatability, mirror approved base images and pin compatible digests.

### Code changes not appearing

Production images are immutable. Rebuild with `docker compose build api` and recreate with `docker compose up -d --force-recreate api`. Development mode bind-mounts source and reloads Uvicorn.

## Multi-platform builds

Docker Buildx can build one image for multiple platforms:

```bash
docker buildx build --platform linux/amd64,linux/arm64 -t bug-triage:1.0.0 .
```

Do not use multi-platform build output for a local-only image without first configuring a builder/exporter.

## Layer caching versus cache mounts

Image layers are stored in the built image and reused through matching Dockerfile instructions and inputs. BuildKit cache mounts are development/build caches that can survive rebuilds but should not contain secrets or runtime data. Dependency manifests are copied before source code to keep dependency layers stable.

Adding Python source changes only the source-copy and project-install layers. Changing `uv.lock` or `pyproject.toml` invalidates dependency resolution and later layers. A frontend source change invalidates the frontend build stage, while a Python change does not rebuild the frontend.

## Public exposure checklist

Before exposing this application publicly:

- Add authentication and authorization.
- Place it behind a TLS-terminating reverse proxy or managed load balancer.
- Manage secrets with an external secrets manager.
- Add centralized logging and metrics.
- Configure database backups.
- Run vulnerability scanning and a supported base-image update process.
- Apply host or orchestrator network policies and rate limits.
- Review CORS, request limits, timeouts, and LLM abuse controls.
