"""A person's decision must never be lost, and a failed run must say so."""

import threading
from unittest.mock import patch

import pytest
from fakes import FakeLLM
from fastapi.testclient import TestClient

from api.main import app
from graph.graph import graph
from Models.bug_model import BugReport, InvestigationPlan, TriageResult


class BrokenLLM(FakeLLM):
    """Fails when it is asked for `broken_schema`."""

    def __init__(self, broken_schema):
        super().__init__()
        self._broken_schema = broken_schema

    def respond(self, schema):
        if schema is self._broken_schema:
            raise RuntimeError("simulated rate limit")
        return super().respond(schema)


class BlockingLLM(FakeLLM):
    """Waits inside its first call, so a test can act while a run is going."""

    def __init__(self):
        super().__init__()
        self.started = threading.Event()
        self.release = threading.Event()

    def respond(self, schema):
        self.started.set()
        assert self.release.wait(timeout=10)
        return super().respond(schema)


@pytest.fixture
def client():
    return TestClient(app)


def _submit(client, llm):
    with patch("Models.Nodes.llm", llm):
        return client.post("/bug-triage", json={"bug_report": "Login broken."})


def _review(client, thread_id, decision, llm, feedback=None):
    with patch("Models.Nodes.llm", llm):
        return client.post(
            "/bug-review",
            json={
                "thread_id": thread_id,
                "decision": decision,
                "feedback": feedback,
            },
        )


def _retry(client, thread_id, llm):
    with patch("Models.Nodes.llm", llm):
        return client.post(f"/bug-triage/{thread_id}/retry")


def _saved_decisions(thread_id):
    config = {"configurable": {"thread_id": thread_id}}
    history = graph.get_state(config).values["review_history"]
    return [item.decision for item in history]


def test_failed_first_run_is_reported_as_failed(client):
    response = _submit(client, BrokenLLM(TriageResult))

    assert response.status_code == 500
    body = response.json()
    assert body["status"] == "failed"
    assert "retry" in body["detail"]

    saved = client.get(f"/bug-triage/{body['thread_id']}")
    assert saved.status_code == 409
    assert saved.json()["status"] == "failed"
    assert saved.json()["thread_id"] == body["thread_id"]


def test_failed_revise_is_reported_as_failed(client):
    thread_id = _submit(client, FakeLLM()).json()["thread_id"]

    response = _review(
        client, thread_id, "revise", BrokenLLM(InvestigationPlan), "Too low."
    )

    assert response.status_code == 500
    assert response.json()["status"] == "failed"
    assert response.json()["thread_id"] == thread_id
    assert client.get(f"/bug-triage/{thread_id}").json()["status"] == "failed"


@pytest.mark.parametrize("decision", ["approve", "reject", "revise"])
def test_review_after_failed_revise_is_refused_without_model_calls(client, decision):
    thread_id = _submit(client, FakeLLM()).json()["thread_id"]
    _review(client, thread_id, "revise", BrokenLLM(InvestigationPlan), "Too low.")
    llm = FakeLLM()

    response = _review(client, thread_id, decision, llm, "Note.")

    assert response.status_code == 409
    assert response.json()["status"] == "failed"
    assert llm.calls == []
    assert _saved_decisions(thread_id) == ["revise"]


def test_retry_after_failed_revise_keeps_the_feedback_and_can_be_approved(client):
    thread_id = _submit(client, FakeLLM()).json()["thread_id"]
    _review(client, thread_id, "revise", BrokenLLM(InvestigationPlan), "Too low.")
    llm = FakeLLM()

    retried = _retry(client, thread_id, llm)

    assert retried.status_code == 200, retried.text
    assert retried.json()["status"] == "awaiting_review"
    assert "Too low." in llm.prompts_for(InvestigationPlan)[0]

    approved = _review(client, thread_id, "approve", FakeLLM())
    assert approved.json()["status"] == "completed"
    assert _saved_decisions(thread_id) == ["revise", "approve"]


def test_retry_after_failed_first_run(client):
    thread_id = _submit(client, BrokenLLM(BugReport)).json()["thread_id"]

    response = _retry(client, thread_id, FakeLLM())

    assert response.status_code == 200, response.text
    assert response.json()["status"] == "awaiting_review"


def test_retry_that_fails_again_is_still_failed(client):
    thread_id = _submit(client, BrokenLLM(TriageResult)).json()["thread_id"]

    response = _retry(client, thread_id, BrokenLLM(TriageResult))

    assert response.status_code == 500
    assert response.json()["status"] == "failed"


def test_retry_is_only_for_failed_runs(client):
    thread_id = _submit(client, FakeLLM()).json()["thread_id"]
    llm = FakeLLM()

    assert _retry(client, thread_id, llm).status_code == 409
    assert _retry(client, "does-not-exist", llm).status_code == 404
    assert llm.calls == []


def test_approve_while_a_revise_runs_is_refused(client):
    thread_id = _submit(client, FakeLLM()).json()["thread_id"]
    llm = BlockingLLM()

    # One patch around both requests: patching from two threads would race.
    with patch("Models.Nodes.llm", llm):
        body = {"thread_id": thread_id, "decision": "revise", "feedback": "Low."}
        revise = threading.Thread(
            target=client.post, args=("/bug-review",), kwargs={"json": body}
        )
        revise.start()
        assert llm.started.wait(timeout=10)

        approve = client.post(
            "/bug-review", json={"thread_id": thread_id, "decision": "approve"}
        )
        retry = client.post(f"/bug-triage/{thread_id}/retry")
        polled = client.get(f"/bug-triage/{thread_id}")

        llm.release.set()
        revise.join(timeout=10)

    assert approve.status_code == 409
    assert approve.json()["status"] == "running"
    assert retry.status_code == 409
    assert polled.status_code == 409
    assert polled.json()["status"] == "running"
    assert polled.json()["thread_id"] == thread_id

    # The revise finished normally and only the revise was recorded.
    assert client.get(f"/bug-triage/{thread_id}").json()["status"] == "awaiting_review"
    assert _saved_decisions(thread_id) == ["revise"]
