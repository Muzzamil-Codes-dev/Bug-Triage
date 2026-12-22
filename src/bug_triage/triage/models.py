"""The data a triage is made of. The API returns these as they are."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel

Status = Literal[
    "queued", "running", "awaiting_review", "approved", "rejected", "failed"
]
StepName = Literal["extract", "duplicates", "assess", "check"]
StepStatus = Literal["pending", "running", "done", "failed"]
SeverityValue = Literal["critical", "high", "medium", "low"]
Supports = Literal["impact", "cause", "component", "context"]
Decision = Literal["approve", "reject", "revise"]
CorrectedField = Literal["severity", "team", "components"]


class Team(BaseModel):
    id: str
    name: str
    description: str


class TeamRef(BaseModel):
    id: str
    name: str


class Severity(BaseModel):
    value: SeverityValue
    reason: str


class Evidence(BaseModel):
    """A quote that was found in the report.

    `start` and `end` count Unicode code points, and `end` is exclusive.
    """

    id: str
    quote: str
    start: int
    end: int
    supports: Supports


class Cause(BaseModel):
    text: str
    evidence_ids: list[str]


class Duplicate(BaseModel):
    id: str
    title: str
    reason: str


class TriageResult(BaseModel):
    title: str
    summary: str
    severity: Severity
    # None if the report does not show which team owns the problem.
    team: TeamRef | None
    components: list[str]
    causes: list[Cause]
    actions: list[str]
    evidence: list[Evidence]
    dropped_evidence: int
    duplicates: list[Duplicate]
    open_questions: list[str]
    corrected_fields: list[CorrectedField] = []


class Step(BaseModel):
    name: StepName
    status: StepStatus


class RunError(BaseModel):
    code: str
    message: str


class Corrections(BaseModel):
    """Fields that the reviewer wants to replace. None means keep."""

    model_config = {"extra": "forbid"}

    severity: SeverityValue | None = None
    team: str | None = None
    components: list[str] | None = None


class Review(BaseModel):
    decision: Decision
    feedback: str | None
    corrections: Corrections | None
    version: int
    created_at: datetime


class Triage(BaseModel):
    id: str
    status: Status
    version: int
    report: str
    created_at: datetime
    updated_at: datetime
    steps: list[Step]
    result: TriageResult | None = None
    error: RunError | None = None
    reviews: list[Review] = []
