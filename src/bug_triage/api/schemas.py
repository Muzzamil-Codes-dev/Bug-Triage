"""Request bodies, and the answers that are not simply a Triage or an Action."""

from datetime import datetime
from typing import Annotated

from pydantic import (
    AfterValidator,
    BaseModel,
    Field,
    StringConstraints,
    ValidationInfo,
    field_validator,
)

from bug_triage.triage.actions import Action, ActionDecision, TrackerName
from bug_triage.triage.models import (
    Corrections,
    Decision,
    SeverityValue,
    Status,
    Team,
    TeamRef,
    Triage,
)


def _is_valid_unicode(text: str) -> str:
    # JSON can carry half of an emoji ("\\ud83d"), which cannot be saved.
    try:
        text.encode()
    except UnicodeEncodeError:
        raise ValueError("The text has broken characters.") from None
    return text


Text = Annotated[str, AfterValidator(_is_valid_unicode)]
ShortText = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=200),
    AfterValidator(_is_valid_unicode),
]


class TriageRequest(BaseModel):
    # The length limit is a setting, so the route checks it.
    report: Text

    @field_validator("report")
    @classmethod
    def not_blank(cls, report: str) -> str:
        if not report.strip():
            raise ValueError("Paste a bug report first.")
        return report


class CorrectionsRequest(Corrections):
    components: list[ShortText] | None = Field(default=None, max_length=20)


class ReviewRequest(BaseModel):
    decision: Decision
    version: int = Field(description="The version of the triage you looked at.")
    feedback: Annotated[Text, StringConstraints(max_length=4000)] | None = Field(
        default=None, validate_default=True
    )
    corrections: CorrectionsRequest | None = None

    @field_validator("feedback")
    @classmethod
    def revise_needs_feedback(cls, feedback: str | None, info: ValidationInfo) -> str | None:
        feedback = (feedback or "").strip() or None
        if info.data.get("decision") == "revise" and feedback is None:
            raise ValueError("Say what should change.")
        return feedback

    @field_validator("corrections")
    @classmethod
    def only_when_approving(
        cls, corrections: CorrectionsRequest | None, info: ValidationInfo
    ) -> CorrectionsRequest | None:
        if corrections and info.data.get("decision") in ("reject", "revise"):
            raise ValueError("Corrections only go with an approval.")
        return corrections


class TriageSummary(BaseModel):
    id: str
    status: Status
    version: int
    title: str | None
    severity: SeverityValue | None
    team: TeamRef | None
    created_at: datetime
    updated_at: datetime


class TriagePage(BaseModel):
    items: list[TriageSummary]
    next_cursor: str | None


class ActionList(BaseModel):
    items: list[Action]
    tracker: TrackerName = Field(description="Where new tickets go.")


class DecisionRequest(BaseModel):
    decision: ActionDecision
    version: int = Field(description="The version of the action you looked at.")


class SeverityOption(BaseModel):
    value: SeverityValue
    description: str


class Options(BaseModel):
    severities: list[SeverityOption]
    teams: list[Team]
    max_report_chars: int
    demo: bool = Field(description="True when the offline demo model is on.")


def summarize(triage: Triage) -> TriageSummary:
    result = triage.result
    return TriageSummary(
        id=triage.id,
        status=triage.status,
        version=triage.version,
        title=result.title if result else None,
        severity=result.severity.value if result else None,
        team=result.team if result else None,
        created_at=triage.created_at,
        updated_at=triage.updated_at,
    )
