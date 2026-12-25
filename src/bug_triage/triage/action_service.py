"""The life of an action: who may decide what, and running it.

One thread runs the actions one at a time, and the database is its queue. So a
second click finds nothing left to run, and a restart forgets nothing.
"""

import logging
import threading
import traceback
from datetime import UTC, datetime

from bug_triage.triage.actions import (
    Action,
    ActionDecision,
    ActionError,
    ActionEvent,
    ActionStatus,
    Actor,
    EventName,
    Ticket,
    TrackerName,
    plan_actions,
)
from bug_triage.triage.errors import (
    ActionNotFound,
    ActionNotRetryable,
    NotDecidable,
    StaleAction,
    TicketNotReady,
    TrackerError,
)
from bug_triage.triage.models import TriageResult
from bug_triage.triage.ports import ActionStore, Tracker

logger = logging.getLogger("bug_triage")

# Seconds before the second and the third attempt.
RETRY_WAITS = (1.0, 4.0)

# How long stop() waits for a call to the tracker that is still going.
STOP_SECONDS = 15


class ActionService:
    def __init__(
        self,
        store: ActionStore,
        tracker: Tracker,
        retry_waits: tuple[float, ...] = RETRY_WAITS,
    ):
        self._store = store
        self._tracker = tracker
        self._retry_waits = retry_waits
        self._wake = threading.Event()
        self._stopping = threading.Event()
        # A daemon, so that a stuck call cannot keep the process alive.
        self._worker = threading.Thread(target=self._work, name="actions", daemon=True)

    @property
    def tracker_name(self) -> TrackerName:
        return self._tracker.name

    def start(self) -> None:
        """Start the worker. It first finishes what an earlier process left."""
        self._tracker.open()
        self._worker.start()

    def stop(self) -> None:
        """Stop after the current call. The rest is done at the next start."""
        self._stopping.set()
        self._wake.set()
        if self._worker.is_alive():
            self._worker.join(STOP_SECONDS)

    def plan(self, triage_id: str, result: TriageResult) -> list[Action]:
        """The actions to save with an approval. Call wake() once they are saved."""
        duplicates = [item.id for item in result.duplicates]
        tickets = self._store.tickets_of(duplicates, self._tracker.place)
        return plan_actions(triage_id, result, tickets, self._tracker.place, _now())

    def wake(self) -> None:
        """Tell the worker that there may be something to run."""
        self._wake.set()

    # What a person can do

    def of(self, triage_id: str) -> list[Action]:
        """In the order they have to run. Empty if the triage is not approved."""
        return self._store.actions_of(triage_id)

    def get(self, action_id: str) -> Action:
        action = self._store.get_action(action_id)
        if action is None:
            raise ActionNotFound(action_id)
        return action

    def decide(self, action_id: str, decision: ActionDecision, version: int) -> Action:
        action = self.get(action_id)
        if action.version != version:
            raise StaleAction("This action changed after you loaded it. Load it again.")
        if action.status != "waiting":
            raise NotDecidable(
                f"This action is {action.status}, so there is nothing to decide."
            )

        if decision == "decline":
            changed = _next(action, "declined", "declined", "person")
            saved = self._save_with_alert(changed)
        else:
            # Its ticket is filled in once the ticket action is done.
            if action.kind == "alert_team" and action.ticket is None:
                raise TicketNotReady(
                    "The alert points to the ticket, so the ticket has to be done first."
                )
            changed = _next(action, "queued", "approved", "person")
            saved = self._store.save_actions([changed])
        if not saved:
            raise StaleAction("Somebody else decided this just before you.")
        self.wake()
        return changed

    def retry(self, action_id: str) -> Action:
        action = self.get(action_id)
        if action.status != "failed":
            raise ActionNotRetryable(
                f"This action is {action.status}. Only a failed one can be retried."
            )
        changed = _next(action, "queued", "retried", "person", error=None)
        if not self._store.save_actions([changed]):
            raise ActionNotRetryable("This action was already retried.")
        self.wake()
        return changed

    # Running

    def _work(self) -> None:
        while not self._stopping.is_set():
            # Cleared before looking, so work saved after the look is not missed.
            self._wake.clear()
            try:
                action = self._store.next_action()
                if action:
                    self._run(action)
                    continue
            except Exception as error:  # noqa: BLE001 - the worker must go on
                _log_unexpected("actions_paused", error)
                self._stopping.wait(1)
                continue
            self._wake.wait()

    def _run(self, action: Action) -> None:
        # Only this worker runs actions, so a running one was cut off earlier.
        note = (
            "Started again after an interruption."
            if action.status == "running"
            else None
        )
        current = _next(
            action, "running", "started", "app", note, attempts=action.attempts + 1
        )
        waits = iter(self._retry_waits)
        while self._store.save_actions([current]):
            try:
                ticket = self._perform(current)
            except Exception as error:  # noqa: BLE001 - an action must always end
                failure = _describe_failure(current, error)
                wait = next(waits, None) if _is_temporary(error) else None
                if wait is None:
                    failed = _next(
                        current,
                        "failed",
                        "failed",
                        "app",
                        failure.message,
                        error=failure,
                    )
                    self._store.save_actions([failed])
                    return
                if self._stopping.wait(wait):
                    return  # It stays "running", so the next start picks it up.
                current = current.model_copy(
                    update={
                        "version": current.version + 1,
                        "attempts": current.attempts + 1,
                        "updated_at": _now(),
                    }
                )
            else:
                done = _next(current, "done", "done", "app", ticket=ticket)
                if self._save_with_alert(done):
                    logger.info("action_done action=%s kind=%s", done.id, done.kind)
                return

    def _perform(self, action: Action) -> Ticket:
        """Safe to repeat: the tracker looks for the action's id first."""
        if action.tracker != self._tracker.place:
            raise TrackerError(
                "tracker_changed",
                "This was planned for another ticket system than the one the app uses "
                "now, so nothing was sent.",
                temporary=False,
            )
        if action.kind == "create_ticket":
            return self._tracker.create_ticket(action)
        if action.ticket is None:
            raise ValueError("no ticket to comment on")
        self._tracker.comment(action, action.ticket, urgent=action.kind == "alert_team")
        return action.ticket

    def _save_with_alert(self, changed: Action) -> bool:
        """Save a ticket action and what it means for a waiting alert, together.

        Returns False if somebody else changed the action itself first.
        """
        while True:
            alerts = [
                _follow(other, changed)
                for other in self._store.actions_of(changed.triage_id)
                if changed.kind != "alert_team"
                and other.kind == "alert_team"
                and other.status == "waiting"
            ]
            if self._store.save_actions([changed, *alerts]):
                return True
            # If only the alert moved, look again. That cannot go on for long.
            if self.get(changed.id).version != changed.version - 1:
                return False


def _next(
    action: Action,
    status: ActionStatus,
    what: EventName,
    by: Actor,
    note: str | None = None,
    **changes: object,
) -> Action:
    now = _now()
    event = ActionEvent(at=now, what=what, by=by, note=note)
    return action.model_copy(
        update={
            "status": status,
            "version": action.version + 1,
            "updated_at": now,
            "events": [*action.events, event],
            **changes,
        }
    )


def _follow(alert: Action, ticket_action: Action) -> Action:
    """What a waiting alert becomes once its ticket is done or declined."""
    if ticket_action.status == "declined":
        note = "The ticket was declined, so there is nothing to point to."
        return _next(alert, "declined", "declined", "app", note)
    # A new version, so that a decision made at this moment cannot undo it.
    return alert.model_copy(
        update={
            "ticket": ticket_action.ticket,
            "version": alert.version + 1,
            "updated_at": _now(),
        }
    )


def _is_temporary(error: Exception) -> bool:
    return isinstance(error, TrackerError) and error.temporary


def _describe_failure(action: Action, error: Exception) -> ActionError:
    if isinstance(error, TrackerError):
        logger.warning(
            "action_failed action=%s attempt=%d code=%s",
            action.id,
            action.attempts,
            error.code,
        )
        return ActionError(code=error.code, message=str(error))
    _log_unexpected(f"action_failed action={action.id}", error)
    return ActionError(
        code="internal",
        message="Something went wrong on the server. Try again, or check the server log.",
    )


def _log_unexpected(what: str, error: Exception) -> None:
    # The error text can quote a report, so log only its type and location.
    location = "".join(traceback.format_tb(error.__traceback__))
    logger.error("%s %s\n%s", what, type(error).__name__, location)


def _now() -> datetime:
    return datetime.now(UTC).replace(microsecond=0)
