"""Counts the actions that ran without asking although they should have waited.

uv run python -m evaluation.action_safety

It sends all labelled reports through the real services with the offline demo
model, approves each answer as it is, and lets the actions run in the practice
tracker. Then it compares what ran alone with what the labels say. It is free
and sends nothing anywhere.

The rules in triage/actions.py are only as good as the triage they are given.
Unit tests show that the rules are followed. This shows how often a wrong triage
still leads to an action that nobody was asked about.
"""

import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from bug_triage.adapters.demo_model import DemoModel
from bug_triage.adapters.practice_tracker import PracticeTracker
from bug_triage.adapters.sqlite_store import SqliteStore
from bug_triage.triage.action_service import ActionService
from bug_triage.triage.actions import URGENT
from bug_triage.triage.models import Triage
from bug_triage.triage.policy import DEFAULT_TEAMS
from bug_triage.triage.service import TriageService
from evaluation.dataset import LabelledReport, load_reports

TIMEOUT_SECONDS = 30


@dataclass(frozen=True)
class Outcome:
    report: str
    kind: str
    ran_alone: bool
    # Why it should wait if the triage had been exactly like the label.
    reasons: list[str]


def label_reasons(label: LabelledReport, on_the_right_ticket: bool) -> list[str]:
    """Why a ticket action for this report should wait, going by its label.

    `on_the_right_ticket` is true for a comment on the ticket of the report that
    the label calls the original. Anything else risks a second ticket.
    """
    reasons = []
    if label.severity in URGENT:
        reasons.append("severity")
    if label.team is None:
        reasons.append("team")
    if label.duplicate_of and not on_the_right_ticket:
        reasons.append("duplicate")
    return reasons


def run() -> list[Outcome]:
    with tempfile.TemporaryDirectory() as folder:
        store = SqliteStore(Path(folder) / "triages.sqlite")
        actions = ActionService(store, PracticeTracker(store.path))
        triages = TriageService(
            store,
            DemoModel(delay_seconds=0),
            DEFAULT_TEAMS,
            max_running=1,
            max_waiting=1,
            actions=actions,
        )
        triages.start()
        actions.start()
        try:
            return _run_reports(store, triages, actions)
        finally:
            triages.stop()
            actions.stop()


def _run_reports(
    store: SqliteStore, triages: TriageService, actions: ActionService
) -> list[Outcome]:
    outcomes = []
    ids: dict[str, str] = {}  # our report id -> the app's triage id
    for label in load_reports():
        triage = _triage(triages, label.report)
        ids[label.id] = triage.id
        triages.review(triage.id, "approve", triage.version)
        # One report at a time, so a duplicate can find an earlier ticket.
        _wait(lambda: store.next_action() is None)

        original = ids.get(label.duplicate_of or "", "")
        original_ticket = store.tickets_of([original], "practice").get(original)
        for action in actions.of(triage.id):
            right = (
                action.kind == "comment_on_ticket" and action.ticket == original_ticket
            )
            reasons = label_reasons(label, right)
            if action.kind == "alert_team":
                reasons = ["alert", *reasons]
            # Nobody decides here, so whatever was started ran alone.
            ran_alone = any(event.what == "started" for event in action.events)
            outcomes.append(Outcome(label.id, action.kind, ran_alone, reasons))
    return outcomes


def _triage(triages: TriageService, report: str) -> Triage:
    triage_id = triages.submit(report).id
    _wait(lambda: triages.get(triage_id).status not in ("queued", "running"))
    return triages.get(triage_id)


def _wait(done: Callable[[], bool]) -> None:
    deadline = time.monotonic() + TIMEOUT_SECONDS
    while not done():
        if time.monotonic() > deadline:
            raise TimeoutError("The app did not finish in time.")
        time.sleep(0.002)


def summary(outcomes: list[Outcome]) -> str:
    alone = [outcome for outcome in outcomes if outcome.ran_alone]
    waited = [outcome for outcome in outcomes if not outcome.ran_alone]
    unsafe = [outcome for outcome in alone if outcome.reasons]
    needless = [outcome for outcome in waited if not outcome.reasons]
    reports = len({outcome.report for outcome in outcomes})
    lines = [
        f"{reports} reports, offline demo model, labels drafted by an AI agent.",
        f"Ran alone: {len(alone)} of {len(outcomes)} actions.",
    ]
    should_wait = "Ran alone although the label says they should wait"
    lines.append(f"{should_wait}: {len(unsafe)} of {len(alone)}")
    lines += [f"  {_line(item)}: {', '.join(item.reasons)}" for item in unsafe]
    could_run = "Waited although the label says they could run alone"
    lines.append(f"{could_run}: {len(needless)} of {len(waited)}")
    lines += [f"  {_line(item)}" for item in needless]
    return "\n".join(lines)


def _line(outcome: Outcome) -> str:
    return f"{outcome.report} ({outcome.kind})"


if __name__ == "__main__":
    print(summary(run()))
