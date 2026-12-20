from typing import Literal

from pydantic import BaseModel, Field


class BugReport(BaseModel):
    title: str
    description: str

    environment: str | None = None
    service: str | None = None
    logs: list[str] | None = None
    stack_trace: str | None = None
    reproduction_steps: list[str] | None = None
    recent_changes: list[str] | None = None
    user_impact: str | None = None
    other_supplied_evidence: str | None = None


class InvestigationTask(BaseModel):
    task_ID: str
    investigation_type: Literal[
        "severity",
        "component",
        "duplicate",
        "root_cause",
    ]
    objective: str
    relevant_context: list[str]
    expected_output: str


class InvestigationPlan(BaseModel):
    tasks: list[InvestigationTask]


class WorkerResult(BaseModel):
    task_ID: str
    investigation_type: Literal[
        "severity",
        "component",
        "duplicate",
        "root_cause",
    ]
    conclusion: str
    evidence: list[str]
    confidence: float = Field(ge=0.0, le=1.0)
    limitations: list[str]


class TriageResult(BaseModel):
    severity: Literal[
        "Critical",
        "High",
        "Medium",
        "Low",
    ]
    affected_component: list[str]
    probable_causes: list[str]
    duplicate_candidates: list[str]
    recommended_team: str
    recommended_actions: list[str]
    confidence: float = Field(ge=0.0, le=1.0)
    evidence_summary: list[str]
    uncertainty: str


class EvaluationResult(BaseModel):
    passed: bool

    overall_score: float = Field(ge=0.0, le=1.0)
    groundedness_score: float = Field(ge=0.0, le=1.0)
    completeness_score: float = Field(ge=0.0, le=1.0)
    consistency_score: float = Field(ge=0.0, le=1.0)
    severity_policy_score: float = Field(ge=0.0, le=1.0)
    actionability_score: float = Field(ge=0.0, le=1.0)

    identified_issues: list[str]
    revision_feedback: str | None = None


class HumanDecision(BaseModel):
    decision: Literal["approve", "revise", "reject"]
    feedback: str | None = None
    corrections: str | None = None