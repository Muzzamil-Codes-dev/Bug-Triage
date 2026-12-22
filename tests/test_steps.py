from fakes import BAD_QUOTE, FACTS, REPORT, ScriptedModel, facts

from bug_triage.triage.answers import Assessment, ExtractedFacts
from bug_triage.triage.policy import DEFAULT_TEAMS
from bug_triage.triage.steps import Job, run_steps


def _run(model, job=None):
    steps = []
    result = run_steps(job or Job(REPORT), model, DEFAULT_TEAMS, steps.append)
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
