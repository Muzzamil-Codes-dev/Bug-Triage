"""Checks on what the model said, in plain code. Nothing here calls a model."""

import re
from dataclasses import dataclass

from bug_triage.triage.answers import Assessment, ExtractedFacts, QuotedEvidence
from bug_triage.triage.models import (
    Cause,
    Duplicate,
    Evidence,
    Severity,
    Team,
    TeamRef,
    TriageResult,
)
from bug_triage.triage.policy import (
    FALLBACK_TEAM,
    ImpactFacts,
    decide_severity,
    find_team,
)

# A person has to read all of this, so long lists are cut.
MAX_EVIDENCE = 12
MAX_LIST_ITEMS = 6


@dataclass(frozen=True)
class CheckedFacts:
    """What the model extracted, after looking up every quote."""

    facts: ExtractedFacts
    evidence: list[Evidence]
    missing_quotes: list[str]


def check_quotes(report: str, facts: ExtractedFacts) -> CheckedFacts:
    evidence = []
    missing_quotes = []
    for number, item in enumerate(facts.evidence[:MAX_EVIDENCE], start=1):
        found = _locate(report, item, evidence_id=f"e{number}")
        if found:
            evidence.append(found)
        else:
            missing_quotes.append(item.quote)
    return CheckedFacts(facts, evidence, missing_quotes)


def _locate(report: str, item: QuotedEvidence, evidence_id: str) -> Evidence | None:
    """Find a quote in the report, allowing only for different white space.

    The saved quote is always cut from the report itself.
    """
    words = item.quote.split()
    if not words:
        return None
    match = re.search(r"\s+".join(re.escape(word) for word in words), report)
    if match is None:
        return None
    return Evidence(
        id=evidence_id,
        quote=match.group(),
        start=match.start(),
        end=match.end(),
        supports=item.supports,
    )


def build_result(
    checked: CheckedFacts,
    assessment: Assessment,
    duplicates: list[Duplicate],
    teams: tuple[Team, ...],
) -> TriageResult:
    """Keep only what the evidence, the team list and the policy support."""
    causes, unsupported = _split_causes(assessment.causes, checked.evidence)
    questions = [
        f"A suggested cause was left out because no quote supports it: {text}"
        for text in unsupported
    ]
    team = find_team(teams, assessment.team_id)
    if team is None:
        team = find_team(teams, FALLBACK_TEAM.id) or FALLBACK_TEAM
        questions.append("No listed team clearly owns this. Which team should take it?")

    return TriageResult(
        title=checked.facts.title,
        summary=checked.facts.summary,
        severity=_severity(checked),
        team=TeamRef(id=team.id, name=team.name),
        components=_clean(assessment.components),
        causes=causes,
        actions=_clean(assessment.actions),
        evidence=checked.evidence,
        dropped_evidence=len(checked.missing_quotes),
        duplicates=duplicates,
        open_questions=_clean(assessment.open_questions) + questions,
    )


def _split_causes(
    causes: list[Cause], evidence: list[Evidence]
) -> tuple[list[Cause], list[str]]:
    """Separate causes with real evidence from the texts of those without."""
    real_ids = {item.id for item in evidence}
    supported = []
    unsupported = []
    for cause in causes[:MAX_LIST_ITEMS]:
        ids = [id for id in dict.fromkeys(cause.evidence_ids) if id in real_ids]
        if ids:
            supported.append(Cause(text=cause.text, evidence_ids=ids))
        else:
            unsupported.append(cause.text)
    return supported, unsupported


def _severity(checked: CheckedFacts) -> Severity:
    facts = checked.facts
    # Without a real quote about the impact, the model's word is not enough.
    has_impact_quote = any(item.supports == "impact" for item in checked.evidence)
    return decide_severity(
        ImpactFacts(
            effect=facts.effect if has_impact_quote else "unknown",
            scope=facts.scope if has_impact_quote else "unknown",
            environment=facts.environment,
            workaround=facts.workaround,
        )
    )


def _clean(items: list[str]) -> list[str]:
    """Drop blanks and repeats, and cut long lists."""
    texts = [item.strip() for item in items]
    return [text for text in dict.fromkeys(texts) if text][:MAX_LIST_ITEMS]
