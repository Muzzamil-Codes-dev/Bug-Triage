"""What follows from an approval, and which of it may run without asking.

These are plain rules. The model has no say in what is done to another system.
"""

from collections.abc import Mapping
from datetime import datetime
from secrets import token_hex
from typing import Literal

from pydantic import BaseModel, Field

from bug_triage.triage.models import SeverityValue, TriageResult
from bug_triage.triage.ticket_text import (
    alert_body,
    comment_body,
    ticket_body,
    ticket_title,
)

ActionKind = Literal["create_ticket", "comment_on_ticket", "alert_team"]
ActionStatus = Literal["waiting", "queued", "running", "done", "failed", "declined"]
ActionDecision = Literal["approve", "decline"]
EventName = Literal[
    "planned", "approved", "declined", "started", "done", "failed", "retried"
]
Actor = Literal["rules", "person", "app"]
TrackerName = Literal["practice", "github"]

URGENT: tuple[SeverityValue, ...] = ("critical", "high")


class Ticket(BaseModel):
    ref: str
    # None if the ticket has no page of its own, as in the practice tracker.
    url: str | None


class ActionError(BaseModel):
    code: str
    message: str


class ActionEvent(BaseModel):
    at: datetime
    what: EventName
    by: Actor
    note: str | None = None


class Action(BaseModel):
    # Also the key that a tracker uses to never do the same action twice.
    id: str
    triage_id: str
    version: int
    kind: ActionKind
    status: ActionStatus
    reason: str = Field(description="Why it runs without asking, or why it waits.")
    title: str
    body: str = Field(description="Exactly the text that will be sent.")
    ticket: Ticket | None = Field(
        description="The ticket it is about: the target, or the one it created."
    )
    error: ActionError | None = None
    attempts: int = 0
    events: list[ActionEvent]
    created_at: datetime
    updated_at: datetime
    # The place it was planned for. "PT-1" means nothing in another tracker, and
    # nobody agreed to send it there. Internal, so the API leaves it out.
    tracker: str = Field(exclude=True)


def reasons_to_wait(
    kind: ActionKind,
    severity: SeverityValue,
    has_team: bool,
    duplicate_without_ticket: bool,
) -> list[str]:
    """Why a person has to agree first. Empty if it may run without asking."""
    reasons = []
    if kind == "alert_team":
        reasons.append("Alerts interrupt people, so a person always decides.")
    if severity in URGENT:
        reasons.append(f"The severity is {severity}.")
    if not has_team:
        reasons.append("No team is set.")
    if duplicate_without_ticket:
        reasons.append(
            "A similar report has no ticket yet, so this could become a second "
            "ticket for the same problem."
        )
    return reasons


def plan_actions(
    triage_id: str,
    result: TriageResult,
    tickets: Mapping[str, Ticket],
    tracker: str,
    now: datetime,
) -> list[Action]:
    """The actions for an approved result, in the order they have to run.

    `tickets` holds the tickets of the duplicates that have one, by triage id.
    """
    duplicates = [item.id for item in result.duplicates]
    target = next((tickets[id] for id in duplicates if id in tickets), None)

    def plan(kind: ActionKind, body: str, ticket: Ticket | None) -> Action:
        reasons = reasons_to_wait(
            kind,
            result.severity.value,
            has_team=result.team is not None,
            duplicate_without_ticket=any(id not in tickets for id in duplicates),
        )
        return Action(
            id=f"act_{token_hex(12)}",
            triage_id=triage_id,
            version=1,
            kind=kind,
            status="waiting" if reasons else "queued",
            reason=" ".join(reasons)
            or f"The severity is {result.severity.value} and a team is set, so this "
            "did not need to ask.",
            title=ticket_title(result),
            body=body,
            ticket=ticket,
            events=[ActionEvent(at=now, what="planned", by="rules")],
            created_at=now,
            updated_at=now,
            tracker=tracker,
        )

    actions = [
        plan("comment_on_ticket", comment_body(result), target)
        if target
        else plan("create_ticket", ticket_body(result), None)
    ]
    if result.severity.value in URGENT:
        # Its ticket is filled in once the action above is done.
        actions.append(plan("alert_team", alert_body(result), None))
    return actions
