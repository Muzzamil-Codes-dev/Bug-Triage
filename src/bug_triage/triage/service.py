"""The life of a triage: which moves are allowed, and running the steps."""

import logging
import threading
import time
import traceback
from collections.abc import Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from secrets import token_hex
from typing import get_args

from pydantic import BaseModel

from bug_triage.triage.action_service import ActionService
from bug_triage.triage.actions import Action
from bug_triage.triage.errors import (
    IdempotencyKeyReused,
    InvalidInput,
    NotRetryable,
    NotReviewable,
    RunFailed,
    StaleVersion,
    TriageNotFound,
)
from bug_triage.triage.models import (
    Corrections,
    Decision,
    Review,
    RunError,
    Severity,
    Status,
    Step,
    StepName,
    Team,
    TeamRef,
    Triage,
    TriageResult,
)
from bug_triage.triage.policy import find_team
from bug_triage.triage.ports import ModelClient, ModelReply, TriageStore
from bug_triage.triage.redaction import hide_secrets
from bug_triage.triage.similar import MAX_CANDIDATES
from bug_triage.triage.steps import Job, run_steps

logger = logging.getLogger("bug_triage")

STEP_NAMES: tuple[StepName, ...] = get_args(StepName)

ALLOWED_MOVES: dict[Status, tuple[Status, ...]] = {
    "queued": ("running", "failed"),
    "running": ("awaiting_review", "failed"),
    "awaiting_review": ("approved", "rejected", "queued"),
    "failed": ("queued",),
    "approved": (),
    "rejected": (),
}

STATUS_AFTER: dict[Decision, Status] = {
    "approve": "approved",
    "reject": "rejected",
    "revise": "queued",
}

# The most the steps can need is extract, one more try, duplicates and assess.
# This limit holds even if somebody later adds a loop by mistake.
MAX_MODEL_CALLS = 4

INTERRUPTED = RunError(
    code="interrupted",
    message="The server stopped before this run finished. Retry to run it again.",
)


class TriageService:
    def __init__(
        self,
        store: TriageStore,
        model: ModelClient,
        teams: tuple[Team, ...],
        max_running: int,
        max_waiting: int,
        actions: ActionService,
    ):
        self._store = store
        self._model = model
        self._teams = teams
        self._max_waiting = max_waiting
        self._actions = actions
        self._pool = ThreadPoolExecutor(max_running, thread_name_prefix="triage")
        self._stopping = threading.Event()

    def start(self) -> None:
        self._store.open()
        self._fail_interrupted_runs()

    def stop(self) -> None:
        """Stop after the current model calls, and drop the runs in the queue."""
        self._stopping.set()
        self._pool.shutdown(cancel_futures=True)
        self._fail_interrupted_runs()

    # What a person can do

    def submit(self, report: str, idempotency_key: str | None = None) -> Triage:
        # One kind of line ending, so that quotes match.
        report = hide_secrets(report.replace("\r\n", "\n"))
        now = _now()
        new = Triage(
            id=f"tri_{token_hex(6)}",
            status="queued",
            version=1,
            report=report,
            created_at=now,
            updated_at=now,
            steps=_waiting_steps(),
        )
        saved = self._store.create(new, idempotency_key, self._max_waiting)
        if saved.id == new.id:
            self._pool.submit(self._run, saved.id)
        elif saved.report != report:
            raise IdempotencyKeyReused(
                "This Idempotency-Key was already used for a different report."
            )
        return saved

    def get(self, triage_id: str) -> Triage:
        triage = self._store.get(triage_id)
        if triage is None:
            raise TriageNotFound(triage_id)
        return triage

    def find(
        self, status: Status | None, limit: int, cursor: str | None
    ) -> tuple[list[Triage], str | None]:
        """One page, and the cursor for the next page if there is one."""
        if cursor is not None and self._store.get(cursor) is None:
            raise InvalidInput("cursor", "This is not a cursor from an earlier page.")
        found = self._store.find(status, limit + 1, before_id=cursor)
        page = found[:limit]
        return page, page[-1].id if len(found) > limit else None

    def review(
        self,
        triage_id: str,
        decision: Decision,
        version: int,
        feedback: str | None = None,
        corrections: Corrections | None = None,
    ) -> Triage:
        triage = self.get(triage_id)
        if triage.version != version:
            raise StaleVersion(
                f"You reviewed version {version}, but this triage is now at "
                f"version {triage.version}. Load it again and check what changed."
            )
        if triage.status != "awaiting_review" or triage.result is None:
            raise NotReviewable(
                f"This triage is {triage.status}, so there is nothing to review."
            )

        result = triage.result
        if corrections:
            result = apply_corrections(result, corrections, self._teams)
        review = Review(
            decision=decision,
            feedback=hide_secrets(feedback) if feedback else None,
            corrections=corrections,
            version=version,
            created_at=_now(),
        )
        changes = {"result": result, "reviews": [*triage.reviews, review]}
        if decision == "revise":
            changes["steps"] = _waiting_steps()

        actions = self._actions.plan(triage_id, result) if decision == "approve" else []
        changed = self._move(triage, STATUS_AFTER[decision], actions, **changes)
        if changed is None:
            raise StaleVersion("Somebody else reviewed this triage just before you.")
        if actions:
            self._actions.wake()
        if changed.status == "queued":
            self._pool.submit(self._run, changed.id)
        return changed

    def retry(self, triage_id: str) -> Triage:
        triage = self.get(triage_id)
        if triage.status != "failed":
            raise NotRetryable(
                f"This triage is {triage.status}. Only a failed one can be retried."
            )
        changed = self._move(triage, "queued", error=None, steps=_waiting_steps())
        if changed is None:
            raise NotRetryable("This triage was already retried.")
        self._pool.submit(self._run, changed.id)
        return changed

    # Running

    def _run(self, triage_id: str) -> None:
        running = self._move(self.get(triage_id), "running")
        if running is None:
            return

        current: StepName = STEP_NAMES[0]

        def on_step(name: StepName) -> None:
            nonlocal current
            current = name
            self._store.save_steps(
                triage_id, running.version, _steps_at(name, "running"), _now()
            )

        def search(words: list[str]) -> list[Triage]:
            return self._store.find_similar(words, triage_id, MAX_CANDIDATES)

        try:
            model = _LimitedModel(self._model, triage_id, self._stopping)
            result = run_steps(_job(running), model, self._teams, search, on_step)
        except Exception as error:  # noqa: BLE001 - a run must always end
            self._move(
                running,
                "failed",
                error=_describe_failure(triage_id, error),
                steps=_steps_at(current, "failed"),
            )
        else:
            self._move(
                running,
                "awaiting_review",
                result=result,
                steps=[Step(name=name, status="done") for name in STEP_NAMES],
            )

    def _move(
        self,
        triage: Triage,
        status: Status,
        actions: Sequence[Action] = (),
        **changes: object,
    ) -> Triage | None:
        """Change the status, and save the actions that follow from it. Returns None if somebody else changed it first."""
        if status not in ALLOWED_MOVES[triage.status]:
            raise ValueError(f"{triage.status} cannot become {status}")
        changed = triage.model_copy(
            update={
                "status": status,
                "version": triage.version + 1,
                "updated_at": _now(),
                **changes,
            }
        )
        saved = self._store.save(
            changed,
            expected_version=triage.version,
            max_waiting=self._max_waiting if status == "queued" else None,
            actions=actions,
        )
        return changed if saved else None

    def _fail_interrupted_runs(self) -> None:
        """Runs live in this process, so none can still be going now."""
        for status in ("queued", "running"):
            while unfinished := self._store.find(status, limit=100, before_id=None):
                for triage in unfinished:
                    steps = [
                        step.model_copy(update={"status": "failed"})
                        if step.status == "running"
                        else step
                        for step in triage.steps
                    ]
                    self._move(triage, "failed", error=INTERRUPTED, steps=steps)


class _LimitedModel:
    """Counts and logs the model calls of one run, and stops at the limit."""

    def __init__(self, model: ModelClient, triage_id: str, stopping: threading.Event):
        self._model = model
        self._triage_id = triage_id
        self._stopping = stopping
        self._calls = 0

    def ask[Answer: BaseModel](
        self,
        instructions: str,
        data: Mapping[str, str],
        answer_type: type[Answer],
    ) -> ModelReply[Answer]:
        if self._stopping.is_set():
            raise RunFailed(INTERRUPTED.code, INTERRUPTED.message)
        if self._calls >= MAX_MODEL_CALLS:
            raise RunFailed(
                "call_limit", "This run needed too many model calls and was stopped."
            )
        self._calls += 1

        started = time.monotonic()
        outcome, tokens = "failed", (0, 0)
        try:
            reply = self._model.ask(instructions, data, answer_type)
            outcome, tokens = "ok", (reply.input_tokens, reply.output_tokens)
            return reply
        finally:
            # Never log the report or the answer: they can hold private data.
            logger.info(
                "model_call triage=%s call=%d answer=%s outcome=%s ms=%d "
                "input_tokens=%d output_tokens=%d",
                self._triage_id,
                self._calls,
                answer_type.__name__,
                outcome,
                (time.monotonic() - started) * 1000,
                *tokens,
            )


def apply_corrections(
    result: TriageResult, corrections: Corrections, teams: tuple[Team, ...]
) -> TriageResult:
    """Put the reviewer's values in, and list the fields that really changed."""
    changes: dict[str, object] = {}

    severity = corrections.severity
    if severity and severity != result.severity.value:
        changes["severity"] = Severity(
            value=severity,
            reason=f"The reviewer changed this from {result.severity.value}.",
        )
    if corrections.team is not None:
        team = find_team(teams, corrections.team)
        if team is None:
            raise InvalidInput("corrections.team", "This team is not in the list.")
        if result.team is None or team.id != result.team.id:
            changes["team"] = TeamRef(id=team.id, name=team.name)
    if corrections.components is not None and corrections.components != result.components:
        changes["components"] = corrections.components

    return result.model_copy(update={**changes, "corrected_fields": list(changes)})


def _job(triage: Triage) -> Job:
    feedback = tuple(
        review.feedback
        for review in triage.reviews
        if review.decision == "revise" and review.feedback
    )
    return Job(triage.report, previous_result=triage.result, feedback=feedback)


def _describe_failure(triage_id: str, error: Exception) -> RunError:
    if isinstance(error, RunFailed):
        logger.warning("run_failed triage=%s code=%s", triage_id, error.code)
        return RunError(code=error.code, message=error.message)
    # The error text can quote the report, so log only its type and location.
    location = "".join(traceback.format_tb(error.__traceback__))
    logger.error("run_failed triage=%s %s\n%s", triage_id, type(error).__name__, location)
    return RunError(
        code="internal",
        message="Something went wrong on the server. Retry, or check the server log.",
    )


def _waiting_steps() -> list[Step]:
    return [Step(name=name, status="pending") for name in STEP_NAMES]


def _steps_at(current: StepName, status: str) -> list[Step]:
    """Steps before the current one are done, and those after it are waiting."""
    position = STEP_NAMES.index(current)
    return [
        Step(
            name=name,
            status="done" if i < position else status if i == position else "pending",
        )
        for i, name in enumerate(STEP_NAMES)
    ]


def _now() -> datetime:
    return datetime.now(UTC).replace(microsecond=0)
