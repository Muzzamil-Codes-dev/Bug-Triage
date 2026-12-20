import operator
from typing import Annotated, NotRequired, TypedDict

from Models.bug_model import (
    BugReport,
    EvaluationResult,
    HumanDecision,
    InvestigationPlan,
    InvestigationTask,
    TriageResult,
    WorkerResult,
)


class BugTriageState(TypedDict):
    raw_bug: str

    bug_report: NotRequired[BugReport]
    investigation_plan: NotRequired[InvestigationPlan]

    worker_results: Annotated[
        list[WorkerResult],
        operator.add,
    ]

    triage_result: NotRequired[TriageResult]
    evaluation: NotRequired[EvaluationResult]

    # Automatic (evaluator-driven) revisions in the current review round.
    revision_count: NotRequired[int]

    # Starts at 1; every human "revise" decision starts a new round.
    review_round: NotRequired[int]

    human_decision: NotRequired[HumanDecision]
    review_history: Annotated[
        list[HumanDecision],
        operator.add,
    ]


class WorkerState(TypedDict):
    task: InvestigationTask
    bug_report: BugReport
    reviewer_feedback: list[str]
