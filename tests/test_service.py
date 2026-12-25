import logging
import threading
import time

import pytest
from fakes import (
    BAD_QUOTE,
    FACTS,
    OUTAGE,
    REPORT,
    BlockingModel,
    FakeTracker,
    ScriptedModel,
    facts,
)

from bug_triage.adapters.sqlite_store import SqliteStore
from bug_triage.triage import service as service_module
from bug_triage.triage.action_service import ActionService
from bug_triage.triage.answers import ExtractedFacts
from bug_triage.triage.errors import (
    NotRetryable,
    NotReviewable,
    StaleVersion,
    TooBusy,
)
from bug_triage.triage.policy import DEFAULT_TEAMS
from bug_triage.triage.service import MAX_MODEL_CALLS, TriageService


@pytest.fixture
def start(tmp_path):
    services = []

    def start_service(model, max_running=2, max_waiting=10) -> TriageService:
        store = SqliteStore(tmp_path / "test.sqlite")
        service = TriageService(
            store,
            model,
            DEFAULT_TEAMS,
            max_running,
            max_waiting,
            ActionService(store, FakeTracker()),
        )
        service.start()
        services.append(service)
        return service

    yield start_service
    for service in services:
        service.stop()


def _wait(service, triage, *statuses):
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        current = service.get(triage.id)
        if current.status in statuses:
            return current
        time.sleep(0.005)
    raise AssertionError(f"still {current.status}")


def _finished(service, triage):
    return _wait(service, triage, "awaiting_review", "failed")


def _step_statuses(triage):
    return [step.status for step in triage.steps]


def test_a_run_goes_from_queued_to_awaiting_review(start):
    model = BlockingModel()
    service = start(model)

    queued = service.submit(REPORT)
    assert (queued.status, queued.version) == ("queued", 1)
    assert _step_statuses(queued) == ["pending"] * 4

    assert model.started.wait(timeout=10)
    running = service.get(queued.id)
    assert (running.status, running.version) == ("running", 2)
    assert _step_statuses(running) == ["running", "pending", "pending", "pending"]

    model.release.set()
    ready = _finished(service, queued)
    assert (ready.status, ready.version) == ("awaiting_review", 3)
    assert _step_statuses(ready) == ["done"] * 4
    assert ready.result.team.id == "identity"


def test_secrets_never_reach_the_model_or_the_database(start, tmp_path):
    model = ScriptedModel()
    service = start(model)

    triage = _finished(service, service.submit(f"{REPORT} password=hunter2"))
    changed = service.review(
        triage.id, "revise", triage.version, feedback="Use password=hunter3 to log in."
    )
    _finished(service, changed)

    assert "password=[HIDDEN]" in triage.report
    assert "hunter" not in str(model.calls)
    service.stop()
    for file in tmp_path.iterdir():
        assert b"hunter" not in file.read_bytes()


def test_a_failed_run_keeps_the_error_and_can_be_retried(start):
    service = start(ScriptedModel(assessments=[OUTAGE]))

    failed = _finished(service, service.submit(REPORT))

    assert failed.status == "failed"
    assert failed.error.code == "model_unavailable"
    assert _step_statuses(failed) == ["done", "done", "failed", "pending"]

    service._model = ScriptedModel()
    retried = service.retry(failed.id)
    assert (retried.status, retried.version, retried.error) == ("queued", 4, None)
    assert _finished(service, retried).status == "awaiting_review"


def test_unexpected_errors_do_not_leak_the_report(start, caplog):
    service = start(ScriptedModel(facts=[ValueError(f"bad value: {REPORT}")]))

    failed = _finished(service, service.submit(REPORT))

    assert failed.error.code == "internal"
    assert REPORT not in failed.error.message
    assert "ValueError" in caplog.text
    assert REPORT not in caplog.text


def test_a_failed_revise_keeps_the_old_result_and_refuses_reviews(start):
    service = start(ScriptedModel())
    ready = _finished(service, service.submit(REPORT))
    service._model = ScriptedModel(facts=[OUTAGE])

    revising = service.review(ready.id, "revise", ready.version, feedback="Too low.")
    failed = _finished(service, revising)

    assert failed.status == "failed"
    assert failed.result == ready.result
    with pytest.raises(StaleVersion):
        service.review(ready.id, "approve", ready.version)
    with pytest.raises(NotReviewable):
        service.review(ready.id, "approve", failed.version)

    service._model = model = ScriptedModel()
    again = _finished(service, service.retry(failed.id))
    assert model.data_for(ExtractedFacts)[0]["reviewer_feedback"] == "1. Too low."
    assert service.review(again.id, "approve", again.version).status == "approved"


def test_approve_while_a_revise_runs_is_refused(start):
    service = start(ScriptedModel())
    ready = _finished(service, service.submit(REPORT))
    service._model = model = BlockingModel()
    service.review(ready.id, "revise", ready.version, feedback="Too low.")
    assert model.started.wait(timeout=10)

    with pytest.raises(StaleVersion):
        service.review(ready.id, "approve", ready.version)
    with pytest.raises(NotReviewable):
        service.review(ready.id, "approve", ready.version + 2)

    model.release.set()
    done = _finished(service, ready)
    assert [review.decision for review in done.reviews] == ["revise"]


def test_only_one_of_many_simultaneous_reviews_counts(start):
    service = start(ScriptedModel())
    ready = _finished(service, service.submit(REPORT))
    barrier = threading.Barrier(12)
    outcomes = []

    def review(number):
        barrier.wait()
        try:
            decision = ("approve", "reject", "revise")[number % 3]
            service.review(ready.id, decision, ready.version, feedback="Why?")
            outcomes.append(decision)
        except StaleVersion:
            outcomes.append("refused")

    threads = [threading.Thread(target=review, args=(i,)) for i in range(12)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert outcomes.count("refused") == 11
    saved = _wait(service, ready, "approved", "rejected", "awaiting_review")
    assert len(saved.reviews) == 1
    assert saved.reviews[0].decision in outcomes


def test_retry_is_only_for_failed_triages(start):
    service = start(ScriptedModel())
    ready = _finished(service, service.submit(REPORT))

    with pytest.raises(NotRetryable):
        service.retry(ready.id)


def test_the_queue_is_limited(start):
    model = BlockingModel()
    service = start(model, max_running=1, max_waiting=2)
    first = service.submit(REPORT)
    _wait(service, first, "running")
    service.submit(REPORT)
    service.submit(REPORT)

    with pytest.raises(TooBusy):
        service.submit(REPORT)

    model.release.set()


def test_runs_that_a_crash_cut_off_are_failed_at_the_next_start(start, tmp_path):
    model = BlockingModel()
    crashed = start(model, max_running=1)
    running = crashed.submit(REPORT)
    _wait(crashed, running, "running")
    queued = crashed.submit(REPORT)

    # The first service is still stuck, as if its process had just died.
    restarted = start(ScriptedModel())

    for triage in (running, queued):
        failed = restarted.get(triage.id)
        assert failed.status == "failed"
        assert failed.error.code == "interrupted"
        assert "running" not in _step_statuses(failed)
    assert _finished(restarted, restarted.retry(running.id)).status == "awaiting_review"

    # Whatever the old run still does cannot overwrite the new one.
    before = restarted.get(running.id)
    model.release.set()
    crashed.stop()
    assert restarted.get(running.id) == before


def test_stopping_does_not_start_another_model_call(start):
    model = BlockingModel()
    service = start(model)
    triage = service.submit(REPORT)
    assert model.started.wait(timeout=10)

    stopping = threading.Thread(target=service.stop)
    stopping.start()
    while not service._stopping.is_set():
        time.sleep(0.001)
    model.release.set()
    stopping.join(timeout=10)

    assert len(model.calls) == 1
    assert service.get(triage.id).error.code == "interrupted"


def test_the_worst_run_stays_within_the_call_limit(start):
    model = ScriptedModel(facts=[facts(evidence=[BAD_QUOTE])])
    service = start(model)

    assert _finished(service, service.submit(REPORT)).status == "awaiting_review"
    assert len(model.calls) == 3

    # The second report finds the first one, which adds the duplicate check.
    assert _finished(service, service.submit(REPORT)).status == "awaiting_review"
    assert len(model.calls) == 3 + MAX_MODEL_CALLS


def test_a_runaway_workflow_is_stopped_at_the_limit(start, monkeypatch):
    def ask_forever(job, model, teams, search, on_step):
        while True:
            model.ask("Again.", {"report": job.report}, ExtractedFacts)

    monkeypatch.setattr(service_module, "run_steps", ask_forever)
    model = ScriptedModel()
    service = start(model)

    failed = _finished(service, service.submit(REPORT))

    assert failed.error.code == "call_limit"
    assert len(model.calls) == MAX_MODEL_CALLS


def test_every_model_call_logs_one_line_without_the_report(start, caplog):
    caplog.set_level(logging.INFO, logger="bug_triage")
    service = start(ScriptedModel())

    triage = _finished(service, service.submit(REPORT))

    lines = [r.getMessage() for r in caplog.records if "model_call" in r.getMessage()]
    assert len(lines) == 2
    assert f"triage={triage.id}" in lines[0]
    assert "input_tokens=100 output_tokens=20" in lines[0]
    assert "ms=" in lines[0]
    assert FACTS.evidence[0].quote not in caplog.text
