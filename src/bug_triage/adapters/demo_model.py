"""An offline stand-in for the model, so anyone can try the app without a key.

It is not a model. It looks for a few words with fixed rules, and its answers
go through the same checks as real ones.
"""

import json
import re
import time
from collections.abc import Mapping

from pydantic import BaseModel

from bug_triage.triage.answers import Assessment, ExtractedFacts, QuotedEvidence
from bug_triage.triage.models import Cause, Supports
from bug_triage.triage.policy import Effect, Environment, Scope, Workaround
from bug_triage.triage.ports import ModelReply

DEMO_NOTE = "This is a demo answer made with simple word rules, not by a model."

_LOST = r"data loss|lost data|deleted|leak|exposed|vulnerab|security"
_CORE = r"checkout|payment|place order|log ?in|sign ?in|password"
_BROKEN = r"\b5\d\d\b|fail|error|crash|cannot|can't|broken|exception|does not work"
_COSMETIC = r"overlap|align|colou?r|typo|cosmetic|spacing|layout|minor"
_IMPACT = rf"{_LOST}|{_BROKEN}|{_COSMETIC}|customers|users"
_STATED_CHANGE = r"^recent change"
_CAUSE = r"deploy|refactor|moved|migrat|upgrad|since v?\d"
_COMPONENT = r"^service:|\bat \w+\.\w+\(|file \"|\bpage\b"
_CONTEXT = r"^environment:|production|staging|chrome|firefox|safari|android|ios\b"

_TEAM_WORDS = (
    ("payments", r"checkout|payment|refund|invoice|\border\b"),
    ("accounts", r"log ?in|sign ?in|password|session|auth"),
    ("web", r"button|page|screen|browser|css|layout"),
    ("platform", r"database|queue|timeout|server|deploy|redis|postgres"),
)


class DemoModel:
    def __init__(self, delay_seconds: float = 1.0):
        # Slow enough to watch the steps move in the UI.
        self._delay_seconds = delay_seconds

    def ask[Answer: BaseModel](
        self,
        instructions: str,
        data: Mapping[str, str],
        answer_type: type[Answer],
    ) -> ModelReply[Answer]:
        time.sleep(self._delay_seconds)
        answers = {ExtractedFacts: _extract, Assessment: _assess}
        return ModelReply(answers[answer_type](data))


def _extract(data: Mapping[str, str]) -> ExtractedFacts:
    report = data["report"]
    sentences = _sentences(report)
    evidence = _pick_quotes(sentences)
    impact = " ".join(item.quote for item in evidence if item.supports == "impact")
    return ExtractedFacts(
        title=_title(sentences),
        summary=_shorten(impact or sentences[0], 240),
        effect=_effect(impact),
        scope=_scope(report),
        environment=_environment(report),
        workaround=_workaround(report),
        evidence=evidence,
    )


def _sentences(report: str) -> list[str]:
    """Pieces of the report, unchanged, so that each one is a real quote."""
    pieces = re.split(r"\n+|(?<=[.!?])\s+", report)
    # Bare headings such as "Logs:" say nothing on their own.
    kept = [piece.strip() for piece in pieces if not re.fullmatch(r"\s*[\w ]*:?\s*", piece)]
    return kept or [report.strip()]


def _pick_quotes(sentences: list[str]) -> list[QuotedEvidence]:
    kinds: tuple[tuple[Supports, str, int], ...] = (
        ("cause", _STATED_CHANGE, 1),
        ("impact", _IMPACT, 2),
        ("cause", _CAUSE, 1),
        ("component", _COMPONENT, 2),
        ("context", _CONTEXT, 1),
    )
    # The title only repeats the report, so it is a weak quote.
    used = {text for text in sentences if _has(r"^title:", text)}
    picked = []
    for supports, pattern, most in kinds:
        matches = [
            text for text in sentences if text not in used and _has(pattern, text)
        ][:most]
        used.update(matches)
        picked += [QuotedEvidence(quote=_cut(text), supports=supports) for text in matches]
    if picked:
        return picked
    return [QuotedEvidence(quote=_cut(sentences[0]), supports="context")]


def _title(sentences: list[str]) -> str:
    return _shorten(re.sub(r"(?i)^title:\s*", "", sentences[0]), 90)


def _effect(impact: str) -> Effect:
    if _has(_LOST, impact):
        return "data_loss_or_security"
    if _has(_COSMETIC, impact):
        return "minor"
    if _has(_BROKEN, impact):
        return "core_function_broken" if _has(_CORE, impact) else "other_function_broken"
    return "unknown"


def _scope(report: str) -> Scope:
    if _has(r"every(one|body)|all (users|customers)", report):
        return "everyone"
    if _has(r"\d+ ?%|many|customers|users", report):
        return "many"
    if _has(r"only|one (user|customer)|some", report):
        return "few"
    return "unknown"


def _environment(report: str) -> Environment:
    if _has(r"\bproduction\b", report):
        return "production"
    if _has(r"\b(staging|test environment|localhost)\b", report):
        return "not_production"
    return "unknown"


def _workaround(report: str) -> Workaround:
    if _has(r"no workaround", report):
        return "no"
    return "yes" if _has(r"workaround|still (save|work)", report) else "unknown"


def _assess(data: Mapping[str, str]) -> Assessment:
    report = data["report"]
    evidence = json.loads(data["evidence"])
    causes = [
        Cause(
            text=f"A recent change may be the cause: {_change(item['quote'])}",
            evidence_ids=[item["id"]],
        )
        for item in evidence
        if item["supports"] == "cause"
    ]
    questions = [DEMO_NOTE]
    if not causes:
        questions.append("What changed shortly before this started?")
    if "reviewer_feedback" in data:
        questions.append("The demo cannot act on your feedback. A real model gets it.")
    return Assessment(
        team_id=_team_id(report, data["teams"]),
        components=_components(report),
        causes=causes,
        actions=[
            "Reproduce the problem with the steps in the report.",
            "Compare the behaviour before and after the most recent change.",
            "Add a test that fails in the same way before fixing it.",
        ],
        open_questions=questions,
    )


def _change(quote: str) -> str:
    return _shorten(re.sub(r"(?i)^recent changes?:\s*", "", quote), 160)


def _team_id(report: str, teams: str) -> str:
    """The configured team whose words occur most, or the fallback team."""
    known = {team["id"] for team in json.loads(teams)}
    counts = {
        team_id: len(re.findall(words, report, re.IGNORECASE))
        for team_id, words in _TEAM_WORDS
        if team_id in known
    }
    best = max(counts, key=counts.__getitem__, default="triage")
    return best if counts.get(best) else "triage"


def _components(report: str) -> list[str]:
    services = re.findall(r"(?im)^service:[ \t]*(\S+)", report)
    classes = re.findall(r"\bat ([A-Z]\w{2,60})\.", report)
    files = re.findall(r'File "([^"\n]{1,120})"', report)
    pages = re.findall(r"(?i)\b(\w{1,30} \w{1,30} page)\b", report)
    return list(dict.fromkeys(services + classes + files + pages))[:4]


def _has(pattern: str, text: str) -> bool:
    return re.search(pattern, text, re.IGNORECASE) is not None


def _cut(text: str, length: int = 200) -> str:
    """Shorten a quote without adding anything to it."""
    return text[:length].strip()


def _shorten(text: str, length: int) -> str:
    return text if len(text) <= length else text[: length - 3].rstrip() + "..."
