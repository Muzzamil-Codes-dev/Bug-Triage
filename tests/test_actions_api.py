"""Actions over HTTP, from the approval to the ticket."""

import time

import pytest
from fakes import REPORT, ScriptedModel, facts
from test_api import assert_problem

ACTION_KEYS = {
    "id", "triage_id", "version", "kind", "status", "reason", "title", "body",
    "ticket", "error", "attempts", "events", "created_at", "updated_at",
}  # fmt: skip


class Actions:
    def __init__(self, api, triage_id):
        self._client = api.client
        self._url = f"/api/v1/triages/{triage_id}/actions"

    def items(self) -> list[dict]:
        response = self._client.get(self._url)
        assert response.status_code == 200, response.text
        return response.json()["items"]

    def settled(self) -> list[dict]:
        """Poll as a real client would, until nothing is queued or running."""
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            items = self.items()
            if not any(item["status"] in ("queued", "running") for item in items):
                return items
            time.sleep(0.01)
        raise AssertionError("still running")

    def decide(self, action, decision="approve", **changes):
        body = {"decision": decision, "version": action["version"], **changes}
        return self._client.post(f"/api/v1/actions/{action['id']}/decisions", json=body)

    def retry(self, action):
        return self._client.post(f"/api/v1/actions/{action['id']}/retry")


def _ready(api):
    return api.finished(api.submit(REPORT).json())


@pytest.fixture
def api(start_api):
    return start_api(ScriptedModel())


def test_the_whole_way_from_approval_to_an_alert(api):
    ready = _ready(api)
    actions = Actions(api, ready["id"])
    assert api.client.get(f"/api/v1/triages/{ready['id']}/actions").json() == {
        "items": [],
        "tracker": "practice",
    }

    approved = api.review(ready, "approve")
    assert approved.status_code == 201
    ticket, alert = actions.items()
    assert set(ticket) == ACTION_KEYS
    assert (ticket["kind"], alert["kind"]) == ("create_ticket", "alert_team")
    assert (ticket["status"], ticket["version"], ticket["ticket"]) == (
        "waiting",
        1,
        None,
    )
    assert ticket["events"][0]["what"] == "planned"
    assert set(ticket["events"][0]) == {"at", "what", "by", "note"}

    assert_problem(actions.decide(alert), 409, "ticket-not-ready")
    response = actions.decide(ticket)
    assert response.status_code == 201
    assert (response.json()["status"], response.json()["version"]) == ("queued", 2)
    assert_problem(actions.decide(ticket), 409, "stale-version")

    ticket, alert = actions.settled()
    assert ticket["ticket"] == {"ref": "PT-1", "url": None}
    assert alert["ticket"] == ticket["ticket"]
    assert_problem(actions.decide(ticket), 409, "not-decidable")
    assert_problem(actions.retry(ticket), 409, "not-retryable")

    assert actions.decide(alert).status_code == 201
    assert [item["status"] for item in actions.settled()] == ["done", "done"]


def test_a_low_severity_runs_without_asking(start_api):
    api = start_api(ScriptedModel(facts=[facts(effect="minor")]))
    ready = _ready(api)

    api.review(ready, "approve")

    [ticket] = Actions(api, ready["id"]).settled()
    assert (ticket["kind"], ticket["status"]) == ("create_ticket", "done")


def test_the_corrections_of_the_reviewer_decide_not_the_model(start_api):
    api = start_api(ScriptedModel(facts=[facts(effect="minor")]))
    ready = _ready(api)

    api.review(ready, "approve", corrections={"severity": "critical"})

    items = Actions(api, ready["id"]).items()
    assert [item["status"] for item in items] == ["waiting", "waiting"]


def test_declining(api):
    ready = _ready(api)
    api.review(ready, "approve")
    actions = Actions(api, ready["id"])

    response = actions.decide(actions.items()[0], "decline")

    assert (response.status_code, response.json()["status"]) == (201, "declined")
    assert [item["status"] for item in actions.items()] == ["declined", "declined"]


@pytest.mark.parametrize("decision", ["reject", "revise"])
def test_only_an_approval_has_actions(api, decision):
    ready = _ready(api)
    api.review(ready, decision, feedback="Why?")

    assert Actions(api, ready["id"]).items() == []


def test_unknown_ids(api):
    missing = {"id": "act_nope", "version": 1}
    actions = Actions(api, "tri_nope")

    assert_problem(api.client.get("/api/v1/triages/tri_nope/actions"), 404, "not-found")
    assert_problem(actions.decide(missing), 404, "not-found")
    assert_problem(actions.retry(missing), 404, "not-found")


@pytest.mark.parametrize(
    ("change", "field"),
    [
        ({"decision": "maybe"}, "decision"),
        ({"version": None}, "version"),
    ],
)
def test_bad_decisions_are_validation_problems(api, change, field):
    ready = _ready(api)
    api.review(ready, "approve")
    actions = Actions(api, ready["id"])

    problem = assert_problem(
        actions.decide(actions.items()[0], **change), 422, "validation"
    )

    assert problem["errors"][0]["field"] == field
    assert actions.items()[0]["status"] == "waiting"
