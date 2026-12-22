"""A scripted model and a few ready answers, shared by the tests."""

import threading

from bug_triage.triage.answers import Assessment, ExtractedFacts, QuotedEvidence
from bug_triage.triage.errors import RunFailed
from bug_triage.triage.models import Cause
from bug_triage.triage.ports import ModelReply

REPORT = "Login returns HTTP 500 since v2. Many customers cannot log in."

FACTS = ExtractedFacts(
    title="Login fails",
    summary="Customers cannot log in since v2.",
    effect="core_function_broken",
    scope="many",
    environment="production",
    workaround="unknown",
    evidence=[
        QuotedEvidence(quote="Many customers cannot log in.", supports="impact"),
        QuotedEvidence(quote="since v2", supports="cause"),
    ],
)

BAD_QUOTE = QuotedEvidence(quote="Datadog shows 9,412 failures", supports="impact")

ASSESSMENT = Assessment(
    team_id="accounts",
    components=["login"],
    causes=[Cause(text="The v2 release broke login.", evidence_ids=["e2"])],
    actions=["Roll back v2."],
    open_questions=["Is every region affected?"],
)


def facts(**changes) -> ExtractedFacts:
    return FACTS.model_copy(update=changes)


def assessment(**changes) -> Assessment:
    return ASSESSMENT.model_copy(update=changes)


class ScriptedModel:
    """Gives the scripted answers in order, and repeats the last of each type.

    An exception in the script is raised instead of returned. Every call is
    kept in `calls` as (answer type, data).
    """

    def __init__(self, facts=(FACTS,), assessments=(ASSESSMENT,)):
        self._scripts = {
            ExtractedFacts: list(facts),
            Assessment: list(assessments),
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
