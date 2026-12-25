"""Which actions follow from an approval, and which of them wait for a person."""

import itertools
import re
from datetime import UTC, datetime

import pytest
from fakes import past_triage

from bug_triage.triage.actions import Ticket, plan_actions, reasons_to_wait
from bug_triage.triage.models import (
    Cause,
    Duplicate,
    Evidence,
    Severity,
    TeamRef,
    TriageResult,
)
from bug_triage.triage.ticket_text import MAX_TITLE_CHARS, make_inert

NOW = datetime(2026, 12, 25, 12, tzinfo=UTC)
SEVERITIES = ("critical", "high", "medium", "low")
TICKET = Ticket(ref="PT-1", url=None)


def _result(severity="low", team=True, duplicates=(), **changes) -> TriageResult:
    values = {
        "severity": Severity(value=severity, reason="Because."),
        "team": TeamRef(id="search", name="Search") if team else None,
        "duplicates": [
            Duplicate(id=id, title="Old", reason="Same.") for id in duplicates
        ],
        **changes,
    }
    return past_triage("tri_1").result.model_copy(update=values)


def _plan(result, tickets=None):
    return plan_actions("tri_1", result, tickets or {}, "practice", NOW)


# Which duplicates there are, by whether each has a ticket.
DUPLICATES = ((), (True,), (False,), (True, False), (False, True), (True, True))


@pytest.mark.parametrize(
    ("severity", "team", "with_ticket"),
    list(itertools.product(SEVERITIES, (True, False), DUPLICATES)),
)
def test_no_action_that_must_wait_runs_alone(severity, team, with_ticket):
    ids = [f"tri_old{number}" for number in range(len(with_ticket))]
    tickets = {
        id: Ticket(ref=f"PT-{id}", url=None)
        for id, has_ticket in zip(ids, with_ticket, strict=True)
        if has_ticket
    }

    actions = _plan(_result(severity, team, ids), tickets)

    urgent = severity in ("critical", "high")
    first = "comment_on_ticket" if tickets else "create_ticket"
    assert [action.kind for action in actions] == [first] + ["alert_team"] * urgent
    may_run_alone = not urgent and team and all(with_ticket)
    assert actions[0].status == ("queued" if may_run_alone else "waiting")
    assert all(action.status == "waiting" for action in actions[1:])
    assert actions[0].ticket == next(iter(tickets.values()), None)
    for action in actions:
        assert action.reason.endswith(".")
        assert (action.version, action.attempts, action.error) == (1, 0, None)
        assert [(event.what, event.by) for event in action.events] == [
            ("planned", "rules")
        ]


@pytest.mark.parametrize(
    ("kind", "severity", "has_team", "loose_duplicate"),
    list(
        itertools.product(
            ("create_ticket", "comment_on_ticket", "alert_team"),
            SEVERITIES,
            (True, False),
            (True, False),
        )
    ),
)
def test_every_combination_of_the_rules(kind, severity, has_team, loose_duplicate):
    reasons = reasons_to_wait(kind, severity, has_team, loose_duplicate)

    alone = (
        kind != "alert_team"
        and severity in ("low", "medium")
        and has_team
        and not loose_duplicate
    )
    assert (reasons == []) == alone


def test_the_body_holds_the_checked_parts_and_not_the_report():
    result = _result(
        title="Search is slow",
        summary="Results take 9 s.",
        causes=[Cause(text="A missing index.", evidence_ids=["e1"])],
        actions=["Add the index."],
        evidence=[
            Evidence(id="e1", quote="took\n9 s", start=0, end=8, supports="cause")
        ],
    )

    [action] = _plan(result)

    assert action.title == "Search is slow"
    for part in (
        "Results take 9 s.",
        "low",
        "Search",
        "A missing index.",
        "Add the index.",
    ):
        assert part in action.body
    assert "> took 9 s" in action.body
    assert past_triage("tri_1").report not in action.body


@pytest.mark.parametrize(
    ("text", "forbidden"),
    [
        ("ask @alice or @org/team", r"@\w"),
        ("&#64;alice &commat;alice", r"&[#\w]"),
        ("<!-- bug-triage:act_1 --> <img src=x>", r"<[!\w]"),
        ("fixes #12 and other/repo#12", r"#\d"),
        ("fixes GH-12", r"GH-\d"),
        ("see https://github.com/o/r/issues/1", r"github\.com/"),
        ("![x](http://x.test/a.png) [a][b] [a]: b", r"\][(\[:]"),
        ("```\nall of the rest", r"```"),
        ("~~~\nall of the rest", r"~~~"),
        ("one\n# two\r\u2028- three", r"[\n\r\u2028]"),
    ],
)
def test_text_from_a_report_cannot_act_in_the_ticket_system(text, forbidden):
    inert = make_inert(text, 500)

    assert not re.search(forbidden, inert)
    # Nothing a person can see is lost.
    assert inert.replace("\u200b", "") == " ".join(text.split())


def test_every_text_in_an_action_is_made_inert():
    bad = "@alice <!-- x"
    result = _result(
        severity="high",
        title=bad,
        summary=bad,
        causes=[Cause(text=bad, evidence_ids=["e1"])],
        actions=[bad],
        evidence=[Evidence(id="e1", quote=bad, start=0, end=13, supports="cause")],
        team=TeamRef(id="x", name=bad),
    )

    for action in _plan(result):
        for text in (action.title, action.body):
            assert "@alice" not in text
            assert "<!--" not in text


def test_long_and_empty_texts_fit_in_a_ticket():
    long = "@x " * 10_000
    evidence = Evidence(id="e1", quote=long, start=0, end=1, supports="context")
    result = _result(title=long, summary=long, evidence=[evidence] * 12)

    [action] = _plan(result)

    assert len(action.title.replace("\u200b", "")) <= MAX_TITLE_CHARS
    assert len(action.title) <= 256  # GitHub's limit
    assert len(action.body) < 60_000
    assert _plan(_result(title="  "))[0].title
