import sqlite3
import threading
from datetime import UTC, datetime

import pytest
from fakes import past_triage

from bug_triage.adapters.sqlite_store import SqliteStore
from bug_triage.triage.actions import Action, ActionEvent, Ticket
from bug_triage.triage.errors import TooBusy
from bug_triage.triage.models import Review, Step, Triage

NOW = datetime(2026, 12, 22, 12, tzinfo=UTC)


@pytest.fixture
def store(tmp_path):
    store = SqliteStore(tmp_path / "new folder" / "test.sqlite")
    store.open()
    return store


def _triage(number: int = 1, **changes) -> Triage:
    values = {
        "id": f"tri_{number}",
        "status": "queued",
        "version": 1,
        "report": "Größe \N{BUG}",
        "created_at": NOW,
        "updated_at": NOW,
        "steps": [Step(name="extract", status="pending")],
    }
    return Triage(**{**values, **changes})


def _together(count, action):
    """Run action(0..count-1) in threads that all start at the same moment."""
    barrier = threading.Barrier(count)
    results = [None] * count

    def run(number):
        barrier.wait()
        try:
            results[number] = action(number)
        except TooBusy as error:
            results[number] = error

    threads = [threading.Thread(target=run, args=(i,)) for i in range(count)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    return results


def test_saves_and_reads_back_everything(store):
    review = Review(
        decision="revise", feedback="No.", corrections=None, version=3, created_at=NOW
    )
    triage = _triage(reviews=[review])

    store.create(triage, None, max_waiting=5)

    assert store.get("tri_1") == triage
    assert store.get("tri_2") is None


def test_opening_again_keeps_the_data(store):
    store.create(_triage(), None, max_waiting=5)

    store.open()

    assert store.get("tri_1") is not None


def test_of_many_reviewers_at_once_exactly_one_wins(store):
    store.create(_triage(status="awaiting_review", version=3), None, max_waiting=5)

    def approve_or_reject(number):
        status = "approved" if number % 2 else "rejected"
        changed = _triage(status=status, version=4, report=f"by {number}")
        return store.save(changed, expected_version=3)

    for _ in range(5):
        results = _together(16, approve_or_reject)
        assert results.count(True) == 1
        assert results.count(False) == 15
        winner = "approved" if results.index(True) % 2 else "rejected"
        assert store.get("tri_1").status == winner
        # Back to the start for the next round.
        again = _triage(status="awaiting_review", version=3)
        assert store.save(again, expected_version=4)


def test_same_idempotency_key_at_once_saves_one_triage(store):
    results = _together(
        16, lambda number: store.create(_triage(number), "key", max_waiting=50).id
    )

    assert len(set(results)) == 1
    assert len(store.find(None, 50, None)) == 1


def test_queue_limit_holds_when_many_submit_at_once(store):
    results = _together(
        16, lambda number: store.create(_triage(number), None, max_waiting=3)
    )

    assert sum(isinstance(result, TooBusy) for result in results) == 13
    assert len(store.find("queued", 50, None)) == 3


def test_queue_limit_also_holds_for_saves(store):
    store.create(_triage(1), None, max_waiting=1)
    store.save(_triage(1, status="failed", version=2), expected_version=1)
    store.create(_triage(2), None, max_waiting=1)

    with pytest.raises(TooBusy):
        store.save(_triage(1, version=3), expected_version=2, max_waiting=1)

    assert store.get("tri_1").status == "failed"


def test_find_is_newest_first_with_status_and_position(store):
    for number in range(1, 6):
        status = "failed" if number % 2 else "approved"
        store.create(_triage(number, status=status), None, max_waiting=5)

    def ids(*args):
        return [triage.id for triage in store.find(*args)]

    assert ids(None, 2, None) == ["tri_5", "tri_4"]
    assert ids(None, 9, "tri_4") == ["tri_3", "tri_2", "tri_1"]
    assert ids("failed", 9, "tri_5") == ["tri_3", "tri_1"]


def test_late_progress_of_an_old_run_is_ignored(store):
    store.create(_triage(version=5), None, max_waiting=5)

    store.save_steps("tri_1", 4, [Step(name="extract", status="done")], NOW)

    assert store.get("tri_1").steps[0].status == "pending"


def _similar(store, *words, exclude_id="tri_new"):
    return [triage.id for triage in store.find_similar(list(words), exclude_id, 5)]


def test_search_leaves_out_itself_rejected_and_unfinished_triages(store):
    store.create(past_triage("tri_good"), None, max_waiting=5)
    store.create(past_triage("tri_rejected", status="rejected"), None, max_waiting=5)
    store.create(past_triage("tri_self"), None, max_waiting=5)
    unfinished = past_triage("tri_unfinished").model_copy(update={"result": None})
    store.create(unfinished, None, max_waiting=5)

    assert _similar(store, "login", exclude_id="tri_self") == ["tri_good"]
    assert _similar(store, "refund") == []
    assert _similar(store) == []


def test_search_puts_the_best_match_first_and_knows_word_endings(store):
    store.create(past_triage("tri_1", report="Refunds and login."), None, 5)
    store.create(past_triage("tri_2", report="Exports crashed twice."), None, 5)

    assert _similar(store, "crash", "export", "login") == ["tri_2", "tri_1"]


def test_the_title_is_indexed_by_the_same_save(store):
    queued = past_triage("tri_1", status="queued", report="Broken.")
    store.create(queued.model_copy(update={"result": None}), None, max_waiting=5)

    done = past_triage("tri_1", status="awaiting_review", report="Broken.", title="Kiwi")
    done = done.model_copy(update={"version": 5})
    assert store.save(done, expected_version=99) is False
    assert _similar(store, "kiwi") == []

    assert store.save(done, expected_version=4) is True
    assert _similar(store, "kiwi") == ["tri_1"]


@pytest.mark.parametrize(
    "word",
    ['"', '" OR "', "NOT", "NEAR(", "title:", "*", "^", "(", "___", "it's", "\N{BUG}", "-"],
)
def test_search_words_cannot_act_as_operators(store, word):
    store.create(past_triage("tri_1"), None, max_waiting=5)

    assert _similar(store, word) == []
    assert _similar(store, word, "login") == ["tri_1"]


def test_triages_from_before_the_search_are_indexed_at_the_start(store):
    store.create(past_triage("tri_1"), None, max_waiting=5)
    db = sqlite3.connect(store.path)
    db.execute("DROP TABLE triage_search")
    db.close()

    store.open()
    store.open()

    assert _similar(store, "login") == ["tri_1"]


def _action(number=1, triage_id="tri_1", **changes) -> Action:
    values = {
        "id": f"act_{number}",
        "triage_id": triage_id,
        "version": 1,
        "kind": "create_ticket",
        "status": "queued",
        "reason": "Because.",
        "title": "Größe \N{BUG}",
        "body": "Text",
        "ticket": Ticket(ref="PT-1", url=None),
        "events": [ActionEvent(at=NOW, what="planned", by="rules")],
        "created_at": NOW,
        "updated_at": NOW,
        "tracker": "practice",
    }
    return Action(**{**values, **changes})


def test_actions_are_saved_only_together_with_the_approval(store):
    store.create(_triage(status="awaiting_review", version=3), None, max_waiting=5)
    approved = _triage(status="approved", version=4)

    assert store.save(approved, expected_version=2, actions=[_action()]) is False
    assert store.actions_of("tri_1") == []

    # The second action breaks a rule of the table, as a full disk might.
    with pytest.raises(sqlite3.IntegrityError):
        store.save(approved, expected_version=3, actions=[_action(), _action()])
    assert store.get("tri_1").status == "awaiting_review"
    assert store.actions_of("tri_1") == []

    assert store.save(approved, expected_version=3, actions=[_action()]) is True
    assert store.actions_of("tri_1") == [_action()]


def test_actions_change_together_or_not_at_all(store):
    store.create(_triage(status="awaiting_review", version=3), None, max_waiting=5)
    alert = _action(2, kind="alert_team", status="waiting")
    approved = _triage(status="approved", version=4)
    store.save(approved, expected_version=3, actions=[_action(), alert])

    first = _action(status="done", version=2)
    stale = alert.model_copy(update={"status": "declined", "version": 5})
    assert store.save_actions([first, stale]) is False
    assert store.actions_of("tri_1") == [_action(), alert]

    second = alert.model_copy(update={"status": "declined", "version": 2})
    assert store.save_actions([first, second]) is True
    assert store.actions_of("tri_1") == [first, second]


def test_a_database_from_before_the_actions_opens_and_works(store):
    store.create(_triage(status="approved"), None, max_waiting=5)
    db = sqlite3.connect(store.path)
    db.execute("DROP TABLE actions")
    db.close()

    store.open()

    assert store.actions_of("tri_1") == []
    assert store.next_action() is None
    assert store.tickets_of(["tri_1"], "practice") == {}
