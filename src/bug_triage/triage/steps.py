"""The workflow: extract, duplicates, assess, check. Plain functions in order."""

import json
from collections.abc import Callable
from dataclasses import dataclass

from bug_triage.triage import prompts
from bug_triage.triage.answers import Assessment, DuplicateMatches, ExtractedFacts
from bug_triage.triage.checks import CheckedFacts, build_result, check_quotes
from bug_triage.triage.models import (
    Duplicate,
    StepName,
    Team,
    Triage,
    TriageResult,
)
from bug_triage.triage.ports import ModelClient
from bug_triage.triage.similar import keep_close, search_words

# Enough of an older report to compare with, without paying for all of it.
MAX_CANDIDATE_CHARS = 1500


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
    search: Callable[[list[str]], list[Triage]],
    on_step: Callable[[StepName], None],
) -> TriageResult:
    """Run every step. `on_step` is called just before each one starts.

    `search` finds past triages that contain any of the given words.
    """
    on_step("extract")
    checked = extract(job, model)

    on_step("duplicates")
    duplicates = find_duplicates(job, checked, search, model)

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


def find_duplicates(
    job: Job,
    checked: CheckedFacts,
    search: Callable[[list[str]], list[Triage]],
    model: ModelClient,
) -> list[Duplicate]:
    """Search past reports, then let the model choose among the few found."""
    words = search_words(checked)
    candidates = {
        triage.id: triage for triage in keep_close(words, search(words)) if triage.result
    }
    if not candidates:
        return []

    data = _shared_data(job)
    data["candidates"] = _to_json(
        [
            {
                "id": triage.id,
                "title": triage.result.title,
                "summary": triage.result.summary,
                "report": triage.report[:MAX_CANDIDATE_CHARS],
            }
            for triage in candidates.values()
        ]
    )
    answer = model.ask(prompts.DUPLICATES, data, DuplicateMatches).answer
    # Only ids that were offered count, and each one only once.
    reasons = {match.id: match.reason for match in answer.matches}
    return [
        Duplicate(id=id, title=triage.result.title, reason=reasons[id])
        for id, triage in candidates.items()
        if id in reasons
    ]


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
