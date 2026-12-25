"""The /api/v1 routes. They translate HTTP and leave the rules to the service."""

from typing import Annotated

from fastapi import APIRouter, Header, Query, Response

from bug_triage.api.problems import problem_docs
from bug_triage.api.schemas import (
    ActionList,
    DecisionRequest,
    Options,
    ReviewRequest,
    SeverityOption,
    TriagePage,
    TriageRequest,
    summarize,
)
from bug_triage.settings import Settings
from bug_triage.triage.action_service import ActionService
from bug_triage.triage.actions import Action
from bug_triage.triage.errors import InvalidInput
from bug_triage.triage.models import Status, Triage
from bug_triage.triage.policy import SEVERITY_DESCRIPTIONS
from bug_triage.triage.service import TriageService

API_PREFIX = "/api/v1"


def make_router(
    service: TriageService, actions: ActionService, settings: Settings
) -> APIRouter:
    router = APIRouter(prefix=API_PREFIX, tags=["triages"])

    @router.post(
        "/triages",
        status_code=202,
        responses=problem_docs(413, 422, 500, 503),
        response_description="Accepted. Poll the address in Location for the result.",
    )
    def submit_report(
        body: TriageRequest,
        response: Response,
        idempotency_key: Annotated[str | None, Header(min_length=1, max_length=200)] = None,
    ) -> Triage:
        """Submit a bug report. The run happens in the background."""
        if len(body.report) > settings.max_report_chars:
            raise InvalidInput(
                "report",
                f"The report has {len(body.report)} characters. "
                f"The limit is {settings.max_report_chars}.",
            )
        triage = service.submit(body.report, idempotency_key)
        response.headers["Location"] = f"{API_PREFIX}/triages/{triage.id}"
        return triage

    @router.get("/triages", responses=problem_docs(422, 500))
    def list_triages(
        status: Status | None = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
        cursor: str | None = None,
    ) -> TriagePage:
        """List triages, newest first."""
        triages, next_cursor = service.find(status, limit, cursor)
        return TriagePage(
            items=[summarize(triage) for triage in triages], next_cursor=next_cursor
        )

    @router.get("/triages/{triage_id}", responses=problem_docs(404, 422, 500))
    def get_triage(triage_id: str) -> Triage:
        """Get one triage. Poll this about once a second while it runs."""
        return service.get(triage_id)

    @router.post(
        "/triages/{triage_id}/reviews",
        status_code=201,
        responses=problem_docs(404, 409, 413, 422, 500, 503),
    )
    def review_triage(triage_id: str, body: ReviewRequest) -> Triage:
        """Approve, reject, or ask for changes."""
        return service.review(
            triage_id, body.decision, body.version, body.feedback, body.corrections
        )

    @router.post(
        "/triages/{triage_id}/retry",
        status_code=202,
        responses=problem_docs(404, 409, 422, 500, 503),
    )
    def retry_triage(triage_id: str) -> Triage:
        """Run a failed triage again."""
        return service.retry(triage_id)

    @router.get("/triages/{triage_id}/actions", responses=problem_docs(404, 422, 500))
    def list_actions(triage_id: str) -> ActionList:
        """What follows from an approval. Empty if the triage is not approved."""
        triage = service.get(triage_id)
        return ActionList(items=actions.of(triage.id), tracker=actions.tracker_name)

    @router.post(
        "/actions/{action_id}/decisions",
        status_code=201,
        responses=problem_docs(404, 409, 413, 422, 500),
    )
    def decide_action(action_id: str, body: DecisionRequest) -> Action:
        """Approve or decline an action that waits for a person."""
        return actions.decide(action_id, body.decision, body.version)

    @router.post(
        "/actions/{action_id}/retry",
        status_code=202,
        responses=problem_docs(404, 409, 422, 500),
    )
    def retry_action(action_id: str) -> Action:
        """Try a failed action again."""
        return actions.retry(action_id)

    @router.get("/options", responses=problem_docs(500))
    def get_options() -> Options:
        """The choices and limits that a client needs to know."""
        return Options(
            severities=[
                SeverityOption(value=value, description=description)
                for value, description in SEVERITY_DESCRIPTIONS.items()
            ],
            teams=list(settings.teams),
            max_report_chars=settings.max_report_chars,
            demo=settings.demo,
        )

    return router
