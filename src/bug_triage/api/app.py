"""Puts the parts together. Nothing is opened until the app starts."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from bug_triage.adapters.demo_model import DemoModel
from bug_triage.adapters.github_tracker import GitHubTracker
from bug_triage.adapters.openai_model import OpenAIModel
from bug_triage.adapters.practice_tracker import PracticeTracker
from bug_triage.adapters.sqlite_store import SqliteStore
from bug_triage.api.body_limit import BodyLimit
from bug_triage.api.frontend import add_frontend
from bug_triage.api.problems import add_problem_handlers, add_problem_schemas
from bug_triage.api.routes import make_router
from bug_triage.settings import Settings, load_settings
from bug_triage.triage.action_service import ActionService
from bug_triage.triage.ports import ModelClient, Tracker
from bug_triage.triage.service import TriageService


def create_app(settings: Settings | None = None, model: ModelClient | None = None) -> FastAPI:
    """Build the app. Tests pass their own settings and model."""
    settings = settings or load_settings()
    store = SqliteStore(settings.database)
    actions = ActionService(store, make_tracker(settings))
    service = TriageService(
        store=store,
        model=model or make_model(settings),
        teams=settings.teams,
        max_running=settings.max_running,
        max_waiting=settings.max_waiting,
        actions=actions,
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        service.start()
        actions.start()
        yield
        service.stop()
        actions.stop()

    app = FastAPI(
        title="Bug Triage API", version="1", lifespan=lifespan, redirect_slashes=False
    )
    app.add_middleware(BodyLimit, max_bytes=settings.max_body_bytes)

    @app.get("/healthz", include_in_schema=False)
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    app.include_router(make_router(service, actions, settings))
    add_problem_handlers(app)
    add_problem_schemas(app)
    add_frontend(app, settings.frontend_dist)
    return app


def make_tracker(settings: Settings) -> Tracker:
    if settings.tickets == "github":
        return GitHubTracker(settings.github_token, settings.github_repo)
    return PracticeTracker(settings.database)


def make_model(settings: Settings) -> ModelClient:
    if settings.demo:
        return DemoModel()
    return OpenAIModel(
        api_key=settings.openai_api_key,
        model=settings.openai_model,
        base_url=settings.openai_base_url,
        timeout_seconds=settings.model_timeout_seconds,
        http_retries=settings.model_http_retries,
    )
