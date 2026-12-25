"""A scripted model and a few ready answers, shared by the tests."""

import threading
from contextlib import contextmanager
from datetime import UTC, datetime

from bug_triage.triage.actions import Ticket
from bug_triage.triage.answers import (
    Assessment,
    DuplicateMatches,
    ExtractedFacts,
    QuotedEvidence,
)
from bug_triage.triage.errors import RunFailed, TrackerError
from bug_triage.triage.models import Cause, Severity, Triage, TriageResult
from bug_triage.triage.ports import ModelReply

REPORT = "Login returns HTTP 500 since v2. Many customers cannot log in."

FACTS = ExtractedFacts(
    title="Login fails",
    summary="Customers cannot log in since v2.",
    effect="core_flow_broken",
    scope="some_users",
    workaround="unknown",
    evidence=[
        QuotedEvidence(quote="Many customers cannot log in.", supports="impact"),
        QuotedEvidence(quote="since v2", supports="cause"),
    ],
)

BAD_QUOTE = QuotedEvidence(quote="Datadog shows 9,412 failures", supports="impact")

ASSESSMENT = Assessment(
    team_id="identity",
    components=["login"],
    causes=[Cause(text="The v2 release broke login.", evidence_ids=["e2"])],
    actions=["Roll back v2."],
    open_questions=["Is every region affected?"],
)


NO_DUPLICATES = DuplicateMatches(matches=[])


def facts(**changes) -> ExtractedFacts:
    return FACTS.model_copy(update=changes)


def assessment(**changes) -> Assessment:
    return ASSESSMENT.model_copy(update=changes)


class ScriptedModel:
    """Gives the scripted answers in order, and repeats the last of each type.

    An exception in the script is raised instead of returned. Every call is
    kept in `calls` as (answer type, data).
    """

    def __init__(
        self,
        facts=(FACTS,),
        assessments=(ASSESSMENT,),
        duplicates=(NO_DUPLICATES,),
    ):
        self._scripts = {
            ExtractedFacts: list(facts),
            Assessment: list(assessments),
            DuplicateMatches: list(duplicates),
        }
        self.calls = []

    def ask(self, instructions, data, answer_type):
        self.calls.append((answer_type, dict(data)))
        script = self._scripts[answer_type]
        answer = script.pop(0) if len(script) > 1 else script[0]
        if isinstance(answer, Exception):
            raise answer
        return ModelReply(answer, input_tokens=100, output_tokens=20)

    def data_for(self, answer_type) -> list[dict]:
        return [data for called, data in self.calls if called is answer_type]


class BlockingModel(ScriptedModel):
    """Waits in every call until the test sets `release`."""

    def __init__(self):
        super().__init__()
        self.started = threading.Event()
        self.release = threading.Event()

    def ask(self, instructions, data, answer_type):
        self.started.set()
        assert self.release.wait(timeout=10)
        return super().ask(instructions, data, answer_type)


OUTAGE = RunFailed("model_unavailable", "The model is away. Retry in a moment.")


def past_triage(id: str, status="approved", report=REPORT, title="Login fails") -> Triage:
    """A triage that already has a result."""
    now = datetime(2026, 12, 1, tzinfo=UTC)
    result = TriageResult(
        title=title,
        summary="Customers cannot log in.",
        severity=Severity(value="high", reason="A core flow is broken."),
        team=None,
        components=[],
        causes=[],
        actions=[],
        evidence=[],
        dropped_evidence=0,
        duplicates=[],
        open_questions=[],
    )
    return Triage(
        id=id,
        status=status,
        version=4,
        report=report,
        created_at=now,
        updated_at=now,
        steps=[],
        result=result,
    )


SLOW = TrackerError("tracker_unavailable", "The tracker is slow.", temporary=True)
REFUSED = TrackerError("tracker_refused", "The tracker said no.", temporary=False)


class FakeTracker:
    """Keeps what it was sent. `script` holds one outcome per call.

    None works. An error in `before` fails without doing the work, and one in
    `after` does the work first, like an answer that got lost.
    """

    name = "practice"
    place = "practice"

    def __init__(self, before=(), after=()):
        self.before, self.after = list(before), list(after)
        self.calls = []
        self.tickets: dict[str, Ticket] = {}
        self.comments: dict[str, tuple[str, bool]] = {}

    def open(self):
        pass

    def create_ticket(self, action):
        with self._outcome(action):
            new = Ticket(ref=f"PT-{len(self.tickets) + 1}", url=None)
            self.tickets.setdefault(action.id, new)
        return self.tickets[action.id]

    def comment(self, action, ticket, urgent):
        with self._outcome(action):
            self.comments.setdefault(action.id, (ticket.ref, urgent))

    @contextmanager
    def _outcome(self, action):
        self.calls.append(action.id)
        before = self.before.pop(0) if self.before else None
        after = self.after.pop(0) if self.after else None
        if before:
            raise before
        yield
        if after:
            raise after


class BlockingTracker(FakeTracker):
    """Waits in every call until the test sets `release`."""

    def __init__(self):
        super().__init__()
        self.started = threading.Event()
        self.release = threading.Event()

    def create_ticket(self, action):
        self.started.set()
        assert self.release.wait(timeout=10)
        return super().create_ticket(action)
