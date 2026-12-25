"""Running actions: decisions, failures, restarts and the practice tracker."""

import logging
import sqlite3
import threading
import time

import pytest
from fakes import (
    REFUSED,
    REPORT,
    SLOW,
    BlockingTracker,
    FakeTracker,
    past_triage,
)

from bug_triage.adapters.practice_tracker import PracticeTracker
from bug_triage.adapters.sqlite_store import SqliteStore
from bug_triage.triage.action_service import ActionService
from bug_triage.triage.errors import (
    ActionNotFound,
    ActionNotRetryable,
    NotDecidable,
    StaleAction,
    TicketNotReady,
)
from bug_triage.triage.models import Duplicate, Severity, TeamRef


@pytest.fixture
def store(tmp_path):
    store = SqliteStore(tmp_path / "test.sqlite")
    store.open()
    return store


@pytest.fixture
def start(store):
    services = []

    def start_service(tracker, retry_waits=(0, 0)) -> ActionService:
        service = ActionService(store, tracker, retry_waits)
        service.start()
        services.append(service)
        return service

    yield start_service
    for service in services:
        service.stop()


def _approve(store, service, severity="low", id="tri_1", team="Search", duplicates=()):
    """Save an approved triage with its actions, as the triage service does."""
    triage = past_triage(id, status="awaiting_review")
    store.create(triage, None, max_waiting=9)
    result = triage.result.model_copy(
        update={
            "severity": Severity(value=severity, reason="Because."),
            "team": TeamRef(id="t", name=team) if team else None,
            "duplicates": [Duplicate(id=i, title="Old", reason="") for i in duplicates],
        }
    )
    approved = triage.model_copy(
        update={"status": "approved", "version": 5, "result": result}
    )
    assert store.save(approved, 4, actions=service.plan(id, result))
    service.wake()
    return service.of(id)


def _wait(service, action, *statuses):
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        current = service.get(action.id)
        if current.status in statuses:
            return current
        time.sleep(0.005)
    raise AssertionError(f"still {current.status}")


def _history(action):
    return [(event.what, event.by) for event in action.events]


def test_a_safe_action_runs_without_asking(store, start):
    tracker = FakeTracker()
    service = start(tracker)

    [action] = _approve(store, service)
    done = _wait(service, action, "done")

    assert done.ticket.ref == "PT-1"
    assert done.attempts == 1
    assert _history(done) == [("planned", "rules"), ("started", "app"), ("done", "app")]
    assert tracker.calls == [action.id]


def test_a_risky_action_waits_and_the_alert_waits_for_its_ticket(store, start):
    tracker = FakeTracker()
    service = start(tracker)
    ticket, alert = _approve(store, service, "critical")
    assert (ticket.status, alert.status, alert.ticket) == ("waiting", "waiting", None)

    with pytest.raises(TicketNotReady):
        service.decide(alert.id, "approve", alert.version)
    assert tracker.calls == []

    queued = service.decide(ticket.id, "approve", ticket.version)
    assert (queued.status, queued.events[-1].by) == ("queued", "person")
    _wait(service, ticket, "done")
    ready = service.get(alert.id)
    assert ready.ticket.ref == "PT-1"
    assert (ready.status, ready.version) == ("waiting", alert.version + 1)

    service.decide(ready.id, "approve", ready.version)
    _wait(service, alert, "done")
    assert tracker.comments == {alert.id: ("PT-1", True)}


def test_declining_the_ticket_also_declines_the_alert(store, start):
    tracker = FakeTracker()
    service = start(tracker)
    ticket, alert = _approve(store, service, "high")

    declined = service.decide(ticket.id, "decline", ticket.version)

    assert (declined.status, declined.events[-1].by) == ("declined", "person")
    alert = service.get(alert.id)
    assert (alert.status, alert.events[-1].by) == ("declined", "app")
    for action in (declined, alert):
        with pytest.raises(NotDecidable):
            service.decide(action.id, "approve", action.version)
        with pytest.raises(ActionNotRetryable):
            service.retry(action.id)
    assert tracker.calls == []


def test_the_alert_can_be_declined_on_its_own(store, start):
    service = start(FakeTracker())
    ticket, alert = _approve(store, service, "high")

    service.decide(alert.id, "decline", alert.version)
    service.decide(ticket.id, "approve", ticket.version)

    assert _wait(service, ticket, "done").ticket.ref == "PT-1"
    assert service.get(alert.id).status == "declined"


def test_of_many_people_deciding_at_once_one_wins_and_it_runs_once(store, start):
    tracker = FakeTracker()
    service = start(tracker)
    ticket, alert = _approve(store, service, "high")
    barrier = threading.Barrier(12)
    outcomes = []

    def decide(number):
        barrier.wait()
        decision = "decline" if number % 2 else "approve"
        try:
            service.decide(ticket.id, decision, ticket.version)
            outcomes.append(decision)
        except StaleAction:
            outcomes.append("refused")

    threads = [threading.Thread(target=decide, args=(i,)) for i in range(12)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert outcomes.count("refused") == 11
    if "approve" in outcomes:
        _wait(service, ticket, "done")
        assert tracker.calls == [ticket.id]
    else:
        assert service.get(alert.id).status == "declined"
        assert tracker.calls == []


def test_a_lost_answer_does_not_make_a_second_ticket(store, start):
    tracker = PracticeTracker(store.path)
    lost = [True, True]
    create = tracker.create_ticket

    def create_but_lose_the_answer(action):
        ticket = create(action)
        if lost and lost.pop():
            raise SLOW
        return ticket

    tracker.create_ticket = create_but_lose_the_answer
    service = start(tracker)

    [action] = _approve(store, service)
    done = _wait(service, action, "done", "failed")

    assert (done.status, done.attempts, done.ticket.ref) == ("done", 3, "PT-1")
    [other] = _approve(store, service, id="tri_2")
    assert _wait(service, other, "done").ticket.ref == "PT-2"


def test_temporary_errors_get_three_attempts_and_a_person_can_retry(store, start):
    tracker = FakeTracker(before=[SLOW, SLOW, SLOW])
    service = start(tracker)

    [action] = _approve(store, service)
    failed = _wait(service, action, "failed")

    assert (failed.attempts, failed.error.code) == (3, "tracker_unavailable")
    assert failed.events[-1].what == "failed"
    with pytest.raises(NotDecidable):
        service.decide(failed.id, "approve", failed.version)

    queued = service.retry(failed.id)
    assert (queued.status, queued.error) == ("queued", None)
    done = _wait(service, action, "done")
    assert done.attempts == 4
    assert [event.what for event in done.events] == [
        "planned", "started", "failed", "retried", "started", "done",
    ]  # fmt: skip
    with pytest.raises(ActionNotRetryable):
        service.retry(done.id)


def test_a_refusal_fails_at_once(store, start):
    tracker = FakeTracker(before=[REFUSED])
    service = start(tracker)

    [action] = _approve(store, service)
    failed = _wait(service, action, "failed")

    assert (failed.attempts, failed.error.message) == (1, str(REFUSED))


def test_an_unexpected_error_leaks_nothing_and_the_worker_goes_on(store, start, caplog):
    caplog.set_level(logging.INFO, logger="bug_triage")
    service = start(FakeTracker(before=[ValueError(f"bad: {REPORT}")]))

    [action] = _approve(store, service)
    failed = _wait(service, action, "failed")
    [other] = _approve(store, service, id="tri_2")
    _wait(service, other, "done")

    assert failed.error.code == "internal"
    assert REPORT not in failed.error.message
    assert "ValueError" in caplog.text
    for private in (REPORT, action.title, action.body):
        assert private not in caplog.text


def test_an_action_cut_off_by_a_crash_is_finished_at_the_next_start(store, start):
    stuck = BlockingTracker()
    crashed = start(stuck)
    [running] = _approve(store, crashed)
    assert stuck.started.wait(timeout=10)
    [queued] = _approve(store, crashed, id="tri_2")
    assert crashed.get(running.id).status == "running"

    # The first service is still stuck, as if its process had just died.
    tracker = FakeTracker()
    restarted = start(tracker)

    done = _wait(restarted, running, "done")
    _wait(restarted, queued, "done")
    assert tracker.calls == [running.id, queued.id]
    assert [event.what for event in done.events].count("started") == 2

    # Whatever the old one still does cannot change the outcome.
    stuck.release.set()
    crashed.stop()
    assert restarted.get(running.id) == done


def test_stopping_between_attempts_leaves_the_action_for_the_next_start(store, start):
    tracker = FakeTracker(before=[SLOW])
    service = start(tracker, retry_waits=(60,))
    [action] = _approve(store, service)
    while not tracker.calls:
        time.sleep(0.001)

    service.stop()

    assert store.get_action(action.id).status == "running"
    assert _wait(start(FakeTracker()), action, "done").error is None


def test_a_duplicate_comments_on_the_ticket_of_the_first(store, start):
    tracker = FakeTracker()
    service = start(tracker)
    [first] = _approve(store, service)
    _wait(service, first, "done")

    [second] = _approve(store, service, id="tri_2", duplicates=["tri_1"])
    _wait(service, second, "done")
    # A comment also ties its triage to the ticket.
    [third] = _approve(store, service, id="tri_3", duplicates=["tri_2"])

    assert (second.kind, second.ticket.ref) == ("comment_on_ticket", "PT-1")
    assert (third.kind, third.ticket.ref) == ("comment_on_ticket", "PT-1")
    assert tracker.comments[second.id] == ("PT-1", False)


def test_a_duplicate_without_a_ticket_makes_the_action_wait(store, start):
    service = start(FakeTracker())
    [first] = _approve(store, service, team=None)
    assert first.status == "waiting"

    [second] = _approve(store, service, id="tri_2", duplicates=["tri_1"])

    assert (second.kind, second.status) == ("create_ticket", "waiting")


def test_nothing_planned_for_one_tracker_goes_to_another(store, start):
    service = start(FakeTracker())
    [done] = _approve(store, service)
    _wait(service, done, "done")
    ticket, _ = _approve(store, service, "high", id="tri_2")
    service.stop()

    elsewhere = FakeTracker()
    elsewhere.place = "github:owner/name"
    service = start(elsewhere)
    service.decide(ticket.id, "approve", ticket.version)

    assert _wait(service, ticket, "failed").error.code == "tracker_changed"
    # The old ticket is not in the new tracker, so it cannot get a comment.
    [new] = _approve(store, service, id="tri_3", duplicates=["tri_1"])
    assert (new.kind, new.status) == ("create_ticket", "waiting")
    assert elsewhere.calls == []


def test_unknown_and_stale(store, start):
    service = start(FakeTracker())
    ticket, _ = _approve(store, service, "high")

    with pytest.raises(StaleAction):
        service.decide(ticket.id, "approve", ticket.version + 1)
    with pytest.raises(ActionNotFound):
        service.decide("act_nope", "approve", 1)
    with pytest.raises(ActionNotFound):
        service.retry("act_nope")
    assert service.of("tri_nope") == []


def test_the_practice_tracker_does_each_thing_once(store, start):
    tracker = PracticeTracker(store.path)
    tracker.open()
    service = ActionService(store, FakeTracker())
    [action] = service.plan("tri_1", past_triage("tri_1").result)[:1]

    ticket = tracker.create_ticket(action)
    assert tracker.create_ticket(action) == ticket
    assert (ticket.ref, ticket.url) == ("PT-1", None)
    for _ in range(2):
        tracker.comment(action.model_copy(update={"id": "act_c"}), ticket, urgent=True)

    with store._connect() as db:
        assert db.execute("SELECT count(*) FROM practice_tickets").fetchone()[0] == 1
        assert db.execute("SELECT count(*) FROM practice_comments").fetchone()[0] == 1
        assert db.execute("SELECT urgent FROM practice_tickets").fetchone()[0] == 1


def test_a_database_error_does_not_end_the_worker(store, start, monkeypatch):
    look = store.next_action
    broken = [sqlite3.OperationalError("disk I/O error")]

    def look_after_an_error():
        if broken:
            raise broken.pop()
        return look()

    monkeypatch.setattr(store, "next_action", look_after_an_error)
    service = start(FakeTracker())

    [action] = _approve(store, service)

    assert _wait(service, action, "done").attempts == 1
