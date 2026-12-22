"""The workflow: extract, duplicates, assess, check. Plain functions in order."""

import json
from collections.abc import Callable
from dataclasses import dataclass

from bug_triage.triage import prompts
from bug_triage.triage.answers import Assessment, ExtractedFacts
from bug_triage.triage.checks import CheckedFacts, build_result, check_quotes
from bug_triage.triage.models import Duplicate, StepName, Team, TriageResult
from bug_triage.triage.ports import ModelClient


@dataclass(frozen=True)
class Job:
    """What one run works on. A revise run also has the earlier round."""

    report: str
    previous_result: TriageResult | None = None
    feedback: tuple[str, ...] = ()


def run_steps(
    job: Job,
    model: ModelClient,
    teams: tuple[Team, ...],
    on_step: Callable[[StepName], None],
) -> TriageResult:
    """Run every step. `on_step` is called just before each one starts."""
    on_step("extract")
    checked = extract(job, model)

    on_step("duplicates")
    duplicates = find_duplicates(checked.facts)

    on_step("assess")
    assessment = assess(job, checked, teams, model)

    on_step("check")
    return build_result(checked, assessment, duplicates, teams)


def extract(job: Job, model: ModelClient) -> CheckedFacts:
    """Extract facts and quotes, with one more try if a quote is not real."""
    data = _shared_data(job)
    first = _extract_once(data, job.report, model)
    if not first.missing_quotes:
        return first

    data["quotes_not_found"] = "\n".join(first.missing_quotes)
    second = _extract_once(data, job.report, model)
    # The second try can be worse, so keep the one with more real quotes.
    return max(second, first, key=lambda checked: len(checked.evidence))


def _extract_once(data: dict[str, str], report: str, model: ModelClient) -> CheckedFacts:
    reply = model.ask(prompts.EXTRACT, data, ExtractedFacts)
    return check_quotes(report, reply.answer)


def find_duplicates(facts: ExtractedFacts) -> list[Duplicate]:
    """There is no search over past reports yet, so none are ever found."""
    return []


def assess(
    job: Job, checked: CheckedFacts, teams: tuple[Team, ...], model: ModelClient
) -> Assessment:
    data = _shared_data(job)
    # Only quotes that are really in the report, so causes cannot rest on others.
    data["evidence"] = _to_json(
        [item.model_dump(include={"id", "quote", "supports"}) for item in checked.evidence]
    )
    data["teams"] = _to_json([team.model_dump() for team in teams])
    return model.ask(prompts.ASSESS, data, Assessment).answer


def _shared_data(job: Job) -> dict[str, str]:
    data = {"report": job.report}
    if job.previous_result:
        data["previous_result"] = job.previous_result.model_dump_json()
    if job.feedback:
        data["reviewer_feedback"] = "\n".join(
            f"{number}. {text}" for number, text in enumerate(job.feedback, start=1)
        )
    return data


def _to_json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False)
