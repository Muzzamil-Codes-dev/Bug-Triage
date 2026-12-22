import pytest
from fakes import BAD_QUOTE, FACTS, REPORT, assessment, facts

from bug_triage.triage.answers import QuotedEvidence
from bug_triage.triage.checks import MAX_EVIDENCE, build_result, check_quotes
from bug_triage.triage.models import Cause
from bug_triage.triage.policy import DEFAULT_TEAMS


def _quotes(*quotes):
    return facts(
        evidence=[QuotedEvidence(quote=quote, supports="impact") for quote in quotes]
    )


def _result(extracted=FACTS, **changes):
    return build_result(
        check_quotes(REPORT, extracted), assessment(**changes), [], DEFAULT_TEAMS
    )


def test_offsets_point_at_the_quote():
    checked = check_quotes(REPORT, FACTS)

    assert checked.missing_quotes == []
    for item in checked.evidence:
        assert REPORT[item.start : item.end] == item.quote


def test_offsets_count_code_points():
    report = "\N{BUG}\N{BUG} Größe: login fails"

    item = check_quotes(report, _quotes("login fails")).evidence[0]

    assert (item.start, item.end) == (10, 21)
    assert "".join(list(report)[item.start : item.end]) == "login fails"


def test_different_white_space_still_matches_and_the_real_text_is_kept():
    item = check_quotes("a\n  b (c)", _quotes("a b (c)")).evidence[0]

    assert item.quote == "a\n  b (c)"


def test_quotes_that_are_not_in_the_report_are_reported():
    checked = check_quotes(REPORT, _quotes("LOGIN returns", "", "  ", "since v2"))

    assert [item.quote for item in checked.evidence] == ["since v2"]
    assert checked.missing_quotes == ["LOGIN returns", "", "  "]


def test_too_much_evidence_is_cut():
    assert len(check_quotes(REPORT, _quotes(*["v2"] * 50)).evidence) == MAX_EVIDENCE


def test_dropped_evidence_takes_its_links_and_causes_with_it():
    extracted = facts(evidence=[BAD_QUOTE, *FACTS.evidence])
    causes = [
        Cause(text="Backed", evidence_ids=["e1", "e3", "e3"]),
        Cause(text="Invented", evidence_ids=["e1", "e99"]),
        Cause(text="Bare", evidence_ids=[]),
    ]

    result = _result(extracted, causes=causes, open_questions=[])

    assert result.dropped_evidence == 1
    assert [item.id for item in result.evidence] == ["e2", "e3"]
    assert result.causes == [Cause(text="Backed", evidence_ids=["e3"])]
    assert len(result.open_questions) == 2
    assert "Invented" in result.open_questions[0]
    assert "Bare" in result.open_questions[1]


def test_severity_comes_from_the_policy():
    result = _result()

    assert result.severity.value == "high"
    assert result.severity.reason == "A core flow is broken for some users."


def test_impact_without_a_real_quote_does_not_count():
    extracted = facts(
        effect="security_breach",
        evidence=[BAD_QUOTE, QuotedEvidence(quote="since v2", supports="cause")],
    )

    assert _result(extracted).severity.value == "medium"


@pytest.mark.parametrize("team_id", ["rockstars", "", None])
def test_no_team_is_better_than_a_made_up_one(team_id):
    result = _result(team_id=team_id)

    assert result.team is None
    assert "Which team" in result.open_questions[-1]


def test_blank_and_repeated_items_are_removed():
    result = _result(components=[" login ", "login", ""], actions=["", "Fix it."])

    assert result.components == ["login"]
    assert result.actions == ["Fix it."]
