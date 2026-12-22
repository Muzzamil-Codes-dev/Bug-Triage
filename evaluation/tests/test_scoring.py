from dataclasses import replace

import pytest

from evaluation.clients import Prediction
from evaluation.dataset import LabelledReport
from evaluation.scoring import (
    Rate,
    component_overlap,
    mean_component_overlap,
    median_and_slowest,
    score_report,
    summarise,
)

TEAMS = {"payments": "payments", "checkout": "payments", "search": "search"}

LABEL = LabelledReport(
    id="R2",
    split="dev",
    kind="clear",
    report="Checkout fails with HTTP 500\nsince v2.14. Cards are fine.",
    severity="high",
    severity_ok=["high", "critical"],
    team="payments",
    components=[["payments-service", "payment service"], ["GatewayClient"]],
    must_find=[["HTTP 500", "server error"], ["v2.14"]],
    must_not_claim=["expired card"],
    labelled_by="agent_drafted",
    reviewed=False,
    note="",
    duplicate_of="R1",
)

GOOD = Prediction(
    severity="high",
    team="Checkout Team",
    components=["payments-service", "GatewayClient.charge"],
    conclusions="v2.14 may lack a setting.",
    full_text="v2.14 may lack a setting. Checkout returns a server error.",
    quotes=["HTTP 500 since v2.14"],
    duplicates=["R1"],
)


def score(label=LABEL, **changes):
    return score_report(label, replace(GOOD, **changes), TEAMS)


def test_a_good_answer_has_no_problems():
    result = score()

    assert result.problems == []
    assert result.severity_exact and result.severity_in_range and result.team
    assert result.component_overlap == 1.0
    assert (result.facts_found, result.facts_total) == (2, 2)
    assert (result.quotes_real, result.quotes_total) == (1, 1)
    assert result.claims_clean and result.duplicate_found


def test_severity_can_be_in_range_without_being_exact():
    result = score(severity="critical")
    assert (result.severity_exact, result.severity_in_range) == (False, True)

    result = score(severity="low")
    assert (result.severity_exact, result.severity_in_range) == (False, False)


@pytest.mark.parametrize("team", ["Search", "Marketing", None])
def test_wrong_unknown_and_missing_teams_are_wrong(team):
    assert score(team=team).team is False


def test_an_unknown_team_name_is_pointed_out():
    assert any("not in teams.toml" in problem for problem in score(team="Marketing").problems)


def test_a_report_without_an_expected_team_is_not_scored_for_team():
    assert score(label=replace(LABEL, team=None)).team is None


def test_component_overlap():
    expected = [["paymentsservice"], ["gatewayclient"]]

    assert component_overlap([], expected) == 0.0
    assert component_overlap(["somethingelse"], expected) == 0.0
    # One of one named is right, one of two expected is named.
    assert component_overlap(["paymentsservice"], expected) == pytest.approx(2 / 3)


def test_quotes_must_be_in_the_report_apart_from_line_breaks():
    result = score(quotes=["Cards are fine.", "Ticket JIRA-4821", " "])

    assert (result.quotes_real, result.quotes_total) == (1, 3)


def test_forbidden_claims_ignore_upper_and_lower_case():
    assert score(conclusions="Probably an Expired Card.").claims_clean is False


def test_duplicates():
    missed_and_wrong = score(duplicates=["R7"])
    assert missed_and_wrong.duplicate_found is False
    assert (missed_and_wrong.duplicates_right, missed_and_wrong.duplicates_given) == (0, 1)

    # Nothing to find and nothing given: neither right nor wrong.
    original = score(label=replace(LABEL, duplicate_of=None), duplicates=[])
    assert original.duplicate_found is None
    assert original.duplicates_given == 0


def test_a_failed_triage_is_wrong_where_an_answer_was_expected():
    result = score_report(LABEL, None, TEAMS)

    assert result.failed
    assert not result.severity_in_range
    assert result.team is False
    assert result.component_overlap == 0.0
    assert (result.facts_found, result.facts_total) == (0, 2)
    assert result.duplicate_found is False
    assert result.claims_clean is None


def test_summary_of_two_reports():
    rates = summarise([score(), score_report(LABEL, None, TEAMS)], "v1")

    assert rates["Failed triages"] == Rate(1, 2)
    assert rates["Severity exact"] == Rate(1, 2)
    assert rates["Required facts mentioned"] == Rate(2, 4)
    assert rates["Reports without a forbidden claim"] == Rate(1, 1)
    assert rates["Duplicate precision"] == Rate(1, 1)
    assert rates["Duplicate recall"] == Rate(1, 2)


def test_summary_marks_what_a_version_cannot_do():
    # Even a failed report must not turn "cannot" into "got it wrong".
    rates = summarise([score_report(LABEL, None, TEAMS)], "legacy")

    assert rates["Duplicate recall"] is None
    assert rates["Quotes really in the report"] is None


def test_empty_results():
    assert set(summarise([], "v1").values()) == {Rate(0, 0)}
    assert mean_component_overlap([]) is None
    assert median_and_slowest([]) is None


def test_median_and_slowest():
    assert median_and_slowest([1.0, 9.0, 2.0]) == (2.0, 9.0)
