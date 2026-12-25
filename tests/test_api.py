"""The real app over HTTP, with a scripted model."""

import dataclasses

import pytest
from fakes import FACTS, OUTAGE, REPORT, BlockingModel, ScriptedModel, assessment

from bug_triage.adapters.demo_model import DemoModel
from bug_triage.adapters.sqlite_store import SqliteStore

TRIAGE_KEYS = {
    "id", "status", "version", "report", "created_at", "updated_at",
    "steps", "result", "error", "reviews",
}  # fmt: skip


@pytest.fixture
def api(start_api):
    return start_api(ScriptedModel())


@pytest.fixture
def ready(api):
    """A triage that waits for a review, at version 3."""
    return api.finished(api.submit(REPORT).json())


def assert_problem(response, status, type_name):
    assert response.status_code == status, response.text
    assert response.headers["content-type"] == "application/problem+json"
    body = response.json()
    assert body["type"] == f"/problems/{type_name}"
    assert body["status"] == status
    assert body["title"]
    assert body["detail"]
    return body


def test_submit_answers_at_once_and_the_result_follows(api):
    response = api.submit(REPORT)

    assert response.status_code == 202
    body = response.json()
    assert set(body) == TRIAGE_KEYS
    assert (body["status"], body["version"]) == ("queued", 1)
    assert (body["result"], body["error"], body["reviews"]) == (None, None, [])
    assert body["created_at"].endswith("Z")
    assert response.headers["location"] == f"/api/v1/triages/{body['id']}"

    done = api.finished(body)
    assert (done["status"], done["version"]) == ("awaiting_review", 3)
    assert done["result"]["severity"]["value"] == "high"
    assert done["result"]["corrected_fields"] == []
    first = done["result"]["evidence"][0]
    assert done["report"][first["start"] : first["end"]] == first["quote"]


@pytest.mark.parametrize(
    ("body", "field"),
    [
        ({"report": "  \n "}, "report"),
        ({}, "report"),
        ({"report": 5}, "report"),
        ({"report": "x" * 20_001}, "report"),
        ([], "body"),
    ],
)
def test_bad_reports_are_validation_problems(api, body, field):
    response = api.client.post("/api/v1/triages", json=body)

    problem = assert_problem(response, 422, "validation")
    assert problem["errors"][0]["field"] == field
    assert problem["errors"][0]["message"]


@pytest.mark.parametrize("content", [b"{not json", b'{"report": "\\ud83d"}', b"\xff"])
def test_broken_json_and_broken_text_are_validation_problems(api, content):
    response = api.client.post(
        "/api/v1/triages",
        content=content,
        headers={"Content-Type": "application/json"},
    )

    assert_problem(response, 422, "validation")


def test_a_report_of_exactly_the_limit_is_accepted(api):
    assert api.submit("\N{BUG}" * 20_000).status_code == 202


def test_a_huge_body_is_refused_before_it_is_read(api):
    response = api.submit("x" * 5_000_000)

    assert_problem(response, 413, "too-large")


def test_a_huge_body_without_a_length_is_refused_too(api):
    chunks = (b"x" * 65_536 for _ in range(100))

    response = api.client.post("/api/v1/triages", content=chunks)

    assert_problem(response, 413, "too-large")


def test_same_idempotency_key_returns_the_same_triage(api):
    first = api.submit(REPORT, **{"Idempotency-Key": "abc"})
    second = api.submit(REPORT, **{"Idempotency-Key": "abc"})
    other = api.submit(REPORT, **{"Idempotency-Key": "xyz"})

    assert second.status_code == 202
    assert second.json()["id"] == first.json()["id"]
    assert second.headers["location"] == first.headers["location"]
    assert other.json()["id"] != first.json()["id"]

    changed = api.submit("Something else.", **{"Idempotency-Key": "abc"})
    assert_problem(changed, 422, "idempotency-key-reused")


def test_too_many_waiting_runs(start_api, settings):
    model = BlockingModel()
    api = start_api(
        model, dataclasses.replace(settings, max_running=1, max_waiting=1)
    )
    api.submit(REPORT)
    assert model.started.wait(timeout=10)
    api.submit(REPORT)

    response = api.submit(REPORT)

    model.release.set()
    assert_problem(response, 503, "too-busy")
    assert response.headers["retry-after"] == "30"


def test_unknown_ids(api):
    missing = {"id": "tri_nope", "version": 1}

    assert_problem(api.client.get("/api/v1/triages/tri_nope"), 404, "not-found")
    assert_problem(api.review(missing, "approve"), 404, "not-found")
    assert_problem(api.retry(missing), 404, "not-found")


def test_wrong_method_on_a_real_address(api):
    response = api.client.delete("/api/v1/triages")

    assert_problem(response, 405, "method-not-allowed")
    assert "POST" in response.headers["allow"]


def test_approve_with_corrections(api, ready):
    response = api.review(
        ready,
        "approve",
        corrections={
            "severity": "critical",
            "team": "platform",
            "components": ready["result"]["components"],
        },
    )

    assert response.status_code == 201
    body = response.json()
    assert (body["status"], body["version"]) == ("approved", 4)
    assert body["result"]["severity"] == {
        "value": "critical",
        "reason": "The reviewer changed this from high.",
    }
    assert body["result"]["team"] == {"id": "platform", "name": "Platform"}
    # The components were sent too, but they are the same as before.
    assert body["result"]["corrected_fields"] == ["severity", "team"]
    assert body["reviews"][0]["version"] == 3
    assert body["reviews"][0]["corrections"]["severity"] == "critical"
    assert api.get(body["id"]) == body


def test_a_missing_team_is_null_and_a_person_can_set_it(start_api):
    api = start_api(ScriptedModel(assessments=[assessment(team_id=None)]))
    ready = api.finished(api.submit(REPORT).json())
    assert ready["result"]["team"] is None
    assert api.client.get("/api/v1/triages").json()["items"][0]["team"] is None

    body = api.review(ready, "approve", corrections={"team": "search"}).json()

    assert body["result"]["team"] == {"id": "search", "name": "Search"}
    assert body["result"]["corrected_fields"] == ["team"]


def test_reject(api, ready):
    body = api.review(ready, "reject", feedback="Not a bug.").json()

    assert body["status"] == "rejected"
    assert body["reviews"][0]["feedback"] == "Not a bug."
    assert_problem(api.review(body, "approve"), 409, "not-reviewable")


def test_revise_runs_again_and_can_then_be_approved(api, ready):
    response = api.review(ready, "revise", feedback="Too low.")

    assert response.status_code == 201
    assert (response.json()["status"], response.json()["version"]) == ("queued", 4)
    assert response.json()["result"] == ready["result"]

    again = api.finished(ready)
    assert (again["status"], again["version"]) == ("awaiting_review", 6)
    assert api.review(again, "approve").json()["status"] == "approved"


@pytest.mark.parametrize(
    ("body", "field"),
    [
        ({"decision": "revise"}, "feedback"),
        ({"decision": "revise", "feedback": "  "}, "feedback"),
        ({"decision": "maybe"}, "decision"),
        ({"decision": "approve", "version": None}, "version"),
        ({"decision": "reject", "corrections": {"severity": "low"}}, "corrections"),
        ({"decision": "approve", "corrections": {"severity": "bad"}}, "corrections.severity"),
        ({"decision": "approve", "corrections": {"team": "nope"}}, "corrections.team"),
        ({"decision": "approve", "corrections": {"title": "x"}}, "corrections.title"),
        (
            {"decision": "approve", "corrections": {"components": [" "]}},
            "corrections.components.0",
        ),
    ],
)
def test_bad_reviews_are_validation_problems(api, ready, body, field):
    response = api.client.post(
        f"/api/v1/triages/{ready['id']}/reviews", json={"version": 3, **body}
    )

    problem = assert_problem(response, 422, "validation")
    assert problem["errors"][0]["field"] == field
    assert api.get(ready["id"]) == ready


def test_a_stale_version_is_refused(api, ready):
    api.review(ready, "revise", feedback="Too low.")
    api.finished(ready)

    problem = assert_problem(api.review(ready, "approve"), 409, "stale-version")

    assert problem["title"] == "This triage changed"
    assert "version 3" in problem["detail"]


def test_failed_run_and_retry(start_api):
    api = start_api(ScriptedModel(facts=[OUTAGE, FACTS]))
    failed = api.finished(api.submit(REPORT).json())

    assert (failed["status"], failed["version"]) == ("failed", 3)
    assert failed["error"] == {"code": OUTAGE.code, "message": OUTAGE.message}
    assert_problem(api.review(failed, "approve"), 409, "not-reviewable")

    response = api.retry(failed)
    assert response.status_code == 202
    assert response.json()["error"] is None
    done = api.finished(failed)
    assert done["status"] == "awaiting_review"
    assert_problem(api.retry(done), 409, "not-retryable")


def test_without_a_key_saved_triages_can_be_read_and_runs_fail_clearly(start_api, api, ready):
    # model=None makes the app build the real one, which has no key here.
    without_key = start_api(None)

    assert without_key.get(ready["id"]) == ready
    failed = without_key.finished(without_key.submit(REPORT).json())
    assert failed["error"]["code"] == "model_unavailable"
    assert "OPENAI_API_KEY" in failed["error"]["message"]


def test_list_pages_through_everything_newest_first(api):
    ids = [api.submit(f"{REPORT} {number}").json()["id"] for number in range(5)]
    for triage_id in ids:
        api.finished({"id": triage_id})

    seen, cursor = [], None
    while True:
        params = {"limit": 2, **({"cursor": cursor} if cursor else {})}
        page = api.client.get("/api/v1/triages", params=params).json()
        seen += [item["id"] for item in page["items"]]
        cursor = page["next_cursor"]
        if cursor is None:
            break

    assert seen == ids[::-1]
    assert set(page["items"][0]) == {
        "id", "status", "version", "title", "severity", "team", "created_at",
        "updated_at",
    }  # fmt: skip
    assert page["items"][0]["severity"] == "high"
    assert page["items"][0]["team"] == {"id": "identity", "name": "Identity"}


def test_list_by_status_and_before_there_is_a_result(start_api):
    model = BlockingModel()
    api = start_api(model)
    api.submit(REPORT)
    assert model.started.wait(timeout=10)

    running = api.client.get("/api/v1/triages?status=running").json()["items"]
    approved = api.client.get("/api/v1/triages?status=approved").json()

    model.release.set()
    assert [running[0][key] for key in ("title", "severity", "team")] == [None] * 3
    assert approved == {"items": [], "next_cursor": None}


@pytest.mark.parametrize("query", ["limit=0", "limit=101", "status=done", "cursor=x"])
def test_bad_list_queries(api, query):
    problem = assert_problem(api.client.get(f"/api/v1/triages?{query}"), 422, "validation")

    assert problem["errors"][0]["field"] == query.split("=")[0]


def test_options(api, start_api, settings):
    body = api.client.get("/api/v1/options").json()

    assert [item["value"] for item in body["severities"]] == [
        "critical", "high", "medium", "low",
    ]  # fmt: skip
    assert set(body["teams"][0]) == {"id", "name", "description"}
    assert body["max_report_chars"] == 20_000
    assert body["demo"] is False

    demo = start_api(None, dataclasses.replace(settings, demo=True))
    assert demo.client.get("/api/v1/options").json()["demo"] is True


def test_the_same_problem_twice_is_a_duplicate_but_not_of_a_rejected_one(
    start_api, settings
):
    api = start_api(DemoModel(delay_seconds=0))
    text = "Checkout fails with HTTP 500 for many customers after the deploy."
    first = api.finished(api.submit(text).json())
    other = api.finished(api.submit("The export button is grey on my phone.").json())
    second = api.finished(api.submit(f"{text} Please help.").json())

    assert other["result"]["duplicates"] == []
    assert [item["id"] for item in second["result"]["duplicates"]] == [first["id"]]
    assert second["result"]["duplicates"][0]["title"] == first["result"]["title"]

    api.review(first, "reject")
    api.review(second, "reject")
    third = api.finished(api.submit(text).json())
    assert third["result"]["duplicates"] == []


def test_unexpected_errors_are_problems_too(api, monkeypatch):
    def broken(*args):
        raise OSError("private detail")

    with monkeypatch.context() as patch:
        patch.setattr(SqliteStore, "find", broken)
        response = api.client.get("/api/v1/triages")

    assert_problem(response, 500, "internal")
    assert "private detail" not in response.text


def test_openapi_documents_every_response(api):
    document = api.client.get("/openapi.json").json()

    documented = {
        f"{method.upper()} {path.removeprefix('/api/v1')}": sorted(details["responses"])
        for path, methods in document["paths"].items()
        for method, details in methods.items()
    }
    assert documented == {
        "POST /triages": ["202", "413", "422", "500", "503"],
        "GET /triages": ["200", "422", "500"],
        "GET /triages/{triage_id}": ["200", "404", "422", "500"],
        "POST /triages/{triage_id}/reviews": [
            "201", "404", "409", "413", "422", "500", "503",
        ],
        "POST /triages/{triage_id}/retry": ["202", "404", "409", "422", "500", "503"],
        "GET /triages/{triage_id}/actions": ["200", "404", "422", "500"],
        "POST /actions/{action_id}/decisions": [
            "201", "404", "409", "413", "422", "500",
        ],
        "POST /actions/{action_id}/retry": ["202", "404", "409", "422", "500"],
        "GET /options": ["200", "500"],
    }  # fmt: skip
    schemas = document["components"]["schemas"]
    assert {"Problem", "ValidationProblem", "FieldError", "Triage"} <= set(schemas)
    assert "tracker" not in schemas["Action"]["properties"]
