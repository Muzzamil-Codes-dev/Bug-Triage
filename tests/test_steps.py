import json

from fakes import BAD_QUOTE, FACTS, REPORT, ScriptedModel, facts, past_triage

from bug_triage.triage.answers import (
    Assessment,
    DuplicateMatch,
    DuplicateMatches,
    ExtractedFacts,
)
from bug_triage.triage.policy import DEFAULT_TEAMS
from bug_triage.triage.steps import Job, run_steps


def _run(model, job=None, past=()):
    steps = []
    result = run_steps(job or Job(REPORT), model, DEFAULT_TEAMS, lambda words: list(past), steps.append)
    assert steps == ["extract", "duplicates", "assess", "check"]
    return result


def test_a_normal_run_makes_two_model_calls():
    model = ScriptedModel()

    result = _run(model)

    assert [called for called, _ in model.calls] == [ExtractedFacts, Assessment]
    assert result.title == "Login fails"
    assert result.dropped_evidence == 0


def test_a_bad_quote_is_retried_once_and_named():
    model = ScriptedModel(facts=[facts(evidence=[BAD_QUOTE]), FACTS])

    result = _run(model)

    first, second = model.data_for(ExtractedFacts)
    assert "quotes_not_found" not in first
    assert second["quotes_not_found"] == BAD_QUOTE.quote
    assert result.dropped_evidence == 0
    assert len(result.evidence) == 2


def test_quotes_that_stay_bad_are_dropped_after_three_calls():
    model = ScriptedModel(facts=[facts(evidence=[BAD_QUOTE])])

    result = _run(model)

    assert len(model.calls) == 3
    assert result.evidence == []
    assert result.dropped_evidence == 1
    assert result.causes == []


def test_a_worse_second_try_is_ignored():
    better = facts(evidence=[*FACTS.evidence, BAD_QUOTE])
    model = ScriptedModel(facts=[better, facts(evidence=[])])

    assert len(_run(model).evidence) == 2


def test_the_model_only_sees_checked_evidence():
    model = ScriptedModel(facts=[facts(evidence=[BAD_QUOTE, *FACTS.evidence])])

    _run(model)

    evidence = model.data_for(Assessment)[0]["evidence"]
    assert BAD_QUOTE.quote not in evidence
    assert "since v2" in evidence


def test_a_revise_run_gets_the_previous_result_and_all_feedback():
    previous = _run(ScriptedModel())
    model = ScriptedModel()

    _run(model, Job(REPORT, previous, ("First note.", "Second note.")))

    for _, data in model.calls:
        assert data["previous_result"] == previous.model_dump_json()
        assert data["reviewer_feedback"] == "1. First note.\n2. Second note."


def _matches(*ids):
    return DuplicateMatches(
        matches=[DuplicateMatch(id=id, reason=f"Same as {id}.") for id in ids]
    )


def test_a_close_past_report_adds_one_call_and_can_be_a_duplicate():
    model = ScriptedModel(duplicates=[_matches("tri_a")])

    result = _run(model, past=[past_triage("tri_a"), past_triage("tri_b")])

    assert [called for called, _ in model.calls] == [
        ExtractedFacts,
        DuplicateMatches,
        Assessment,
    ]
    offered = json.loads(model.data_for(DuplicateMatches)[0]["candidates"])
    assert [item["id"] for item in offered] == ["tri_a", "tri_b"]
    assert [(item.id, item.title) for item in result.duplicates] == [
        ("tri_a", "Login fails")
    ]


def test_ids_that_were_not_offered_or_are_repeated_are_ignored():
    answer = _matches("JIRA-4821", "tri_a", "tri_a", "tri_unknown")
    model = ScriptedModel(duplicates=[answer])

    result = _run(model, past=[past_triage("tri_a")])

    assert [item.id for item in result.duplicates] == ["tri_a"]


def test_past_reports_with_few_shared_words_do_not_cost_a_call():
    model = ScriptedModel(duplicates=[_matches("tri_a")])
    far = past_triage("tri_a", report="The login logo has the wrong colour.")
    far.result.title = "Wrong logo colour"
    far.result.summary = ""

    result = _run(model, past=[far])

    assert len(model.calls) == 2
    assert result.duplicates == []


def test_the_worst_run_makes_four_calls():
    model = ScriptedModel(facts=[facts(evidence=[BAD_QUOTE])])

    _run(model, past=[past_triage("tri_a")])

    assert len(model.calls) == 4
