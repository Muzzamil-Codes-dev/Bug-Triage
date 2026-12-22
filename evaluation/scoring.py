"""Compares predictions with the labels. Plain code, no model."""

import re
from dataclasses import dataclass, field
from statistics import mean, median

from evaluation.clients import Prediction
from evaluation.dataset import LabelledReport, simplify_team


@dataclass
class ReportScore:
    """How one report went. None or an empty total means "not scored"."""

    id: str
    failed: bool = False
    severity_exact: bool = False
    severity_in_range: bool = False
    team: bool | None = False
    component_overlap: float | None = 0.0
    quotes_real: int = 0
    quotes_total: int = 0
    facts_found: int | None = 0
    facts_total: int = 0
    claims_clean: bool | None = None
    duplicates_right: int = 0
    duplicates_given: int = 0
    duplicate_found: bool | None = None
    problems: list[str] = field(default_factory=list)


def score_report(label: LabelledReport, prediction: Prediction | None, teams: dict[str, str]) -> ReportScore:
    """A failed triage counts as wrong everywhere an answer was expected.

    Otherwise a version could improve its score by failing on hard reports.
    """
    score = ReportScore(id=label.id)
    if prediction is None:
        score.failed = True
        score.team = None if label.team is None else False
        score.component_overlap = 0.0 if label.components else None
        score.facts_total = len(label.must_find)
        score.duplicate_found = False if label.duplicate_of else None
        score.problems.append("no result")
        return score

    _score_severity(score, label, prediction)
    _score_team(score, label, prediction, teams)
    _score_components(score, label, prediction)
    _score_texts(score, label, prediction)
    _score_duplicates(score, label, prediction)
    return score


def _score_severity(score: ReportScore, label: LabelledReport, prediction: Prediction) -> None:
    score.severity_exact = prediction.severity == label.severity
    score.severity_in_range = prediction.severity in label.severity_ok
    if not score.severity_exact:
        where = "within range" if score.severity_in_range else "outside range"
        score.problems.append(f"severity {prediction.severity}, expected {label.severity} ({where})")


def _score_team(score: ReportScore, label: LabelledReport, prediction: Prediction, teams: dict[str, str]) -> None:
    if label.team is None:
        score.team = None
        return
    team = teams.get(simplify_team(prediction.team or ""))
    score.team = team == label.team
    if not score.team:
        unknown = "" if team else ", not in teams.toml"
        score.problems.append(f"team {prediction.team!r}{unknown}, expected {label.team}")


def _score_components(score: ReportScore, label: LabelledReport, prediction: Prediction) -> None:
    if not label.components:
        score.component_overlap = None
        return
    given = [_letters(name) for name in prediction.components]
    expected = [[_letters(name) for name in spellings] for spellings in label.components]
    score.component_overlap = component_overlap(given, expected)
    if score.component_overlap < 1:
        wanted = [spellings[0] for spellings in label.components]
        score.problems.append(f"components {prediction.components}, expected {wanted}")


def component_overlap(given: list[str], expected: list[list[str]]) -> float:
    """F1: 1.0 when every expected component is named and nothing else is."""

    def matches(name: str, spellings: list[str]) -> bool:
        return any(spelling in name for spelling in spellings)

    if not given:
        return 0.0
    recall = mean(any(matches(name, spellings) for name in given) for spellings in expected)
    precision = mean(any(matches(name, spellings) for spellings in expected) for name in given)
    return 2 * precision * recall / (precision + recall) if precision + recall else 0.0


def _score_texts(score: ReportScore, label: LabelledReport, prediction: Prediction) -> None:
    if prediction.quotes is not None:
        report = _one_line(label.report)
        # An empty quote is "in" every text, so it has to be ruled out.
        made_up = [quote for quote in prediction.quotes if not quote.strip() or _one_line(quote) not in report]
        score.quotes_total = len(prediction.quotes)
        score.quotes_real = score.quotes_total - len(made_up)
        score.problems += [f"quote not in the report: {quote!r}" for quote in made_up]

    if prediction.full_text is None:
        score.facts_found = None
    else:
        text = _one_line(prediction.full_text).casefold()
        missing = [spellings for spellings in label.must_find if not any(s.casefold() in text for s in spellings)]
        score.facts_total = len(label.must_find)
        score.facts_found = score.facts_total - len(missing)
        score.problems += [f"fact not mentioned: {spellings[0]!r}" for spellings in missing]

    if prediction.conclusions is not None:
        text = _one_line(prediction.conclusions).casefold()
        claimed = [phrase for phrase in label.must_not_claim if phrase.casefold() in text]
        score.claims_clean = not claimed
        score.problems += [f"forbidden claim: {phrase!r}" for phrase in claimed]


def _score_duplicates(score: ReportScore, label: LabelledReport, prediction: Prediction) -> None:
    if prediction.duplicates is None:
        return
    given = set(prediction.duplicates)
    score.duplicates_given = len(given)
    score.duplicates_right = int(label.duplicate_of in given)
    if label.duplicate_of:
        score.duplicate_found = label.duplicate_of in given
        if not score.duplicate_found:
            score.problems.append(f"missed duplicate {label.duplicate_of}")
    wrong = sorted(given - {label.duplicate_of})
    if wrong:
        score.problems.append(f"wrong duplicates {wrong}")


# Measures a version cannot take part in, because it has no such output.
NOT_SCORED = {
    "legacy": {"Quotes really in the report", "Duplicate precision", "Duplicate recall"},
    "v1": set(),
    "baseline": {
        "Required facts mentioned",
        "Reports without a forbidden claim",
        "Quotes really in the report",
    },
}


@dataclass(frozen=True)
class Rate:
    hits: int
    total: int


def summarise(scores: list[ReportScore], version: str) -> dict[str, Rate | None]:
    """Hits and totals per measure, or None where the version is not scored."""

    def share(values: list[bool | None]) -> Rate:
        answered = [value for value in values if value is not None]
        return Rate(sum(answered), len(answered))

    facts = [score for score in scores if score.facts_found is not None]
    rates = {
        "Failed triages": share([score.failed for score in scores]),
        "Severity exact": share([score.severity_exact for score in scores]),
        "Severity within range": share([score.severity_in_range for score in scores]),
        "Team": share([score.team for score in scores]),
        "Required facts mentioned": Rate(sum(s.facts_found for s in facts), sum(s.facts_total for s in facts)),
        "Reports without a forbidden claim": share([score.claims_clean for score in scores]),
        "Quotes really in the report": Rate(sum(s.quotes_real for s in scores), sum(s.quotes_total for s in scores)),
        "Duplicate precision": Rate(
            sum(s.duplicates_right for s in scores), sum(s.duplicates_given for s in scores)
        ),
        "Duplicate recall": share([score.duplicate_found for score in scores]),
    }
    return {name: None if name in NOT_SCORED[version] else rate for name, rate in rates.items()}


def mean_component_overlap(scores: list[ReportScore]) -> float | None:
    values = [score.component_overlap for score in scores if score.component_overlap is not None]
    return mean(values) if values else None


def median_and_slowest(seconds: list[float]) -> tuple[float, float] | None:
    return (median(seconds), max(seconds)) if seconds else None


def _letters(text: str) -> str:
    return re.sub(r"[\W_]+", "", text.lower())


def _one_line(text: str) -> str:
    return " ".join(text.split())
