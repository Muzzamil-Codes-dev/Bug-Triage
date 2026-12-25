"""The words that go into a ticket.

They come from a report, or from a model that read one, so nobody has vetted
them. Ticket systems give some characters a meaning: "@name" notifies a person
and "<!--" hides text. An invisible space after such a character takes the
meaning away, and people still see the same words.
"""

import re

from bug_triage.triage.models import Severity, TeamRef, TriageResult

INVISIBLE_SPACE = "\u200b"

# GitHub allows 256, and in the worst case every character gets a space.
MAX_TITLE_CHARS = 120
MAX_TEXT_CHARS = 1000
MAX_QUOTE_CHARS = 500

_ACTIVE = re.compile(
    r"(?i)"
    r"[@<&](?=\S)"  # names, HTML and comments, and "&#64;" for "@"
    r"|#(?=\d)|\bGH-(?=\d)|github\.com(?=/)"  # mentions of other tickets
    r"|\](?=[(\[:])"  # links and images
    r"|`(?=`)|~(?=~)"  # code blocks that would swallow the rest
)


def make_inert(text: str, max_chars: int) -> str:
    """One line of plain words that does nothing in a ticket system."""
    line = " ".join(text.split())
    if len(line) > max_chars:
        line = line[: max_chars - 3].rstrip() + "..."
    return _ACTIVE.sub(lambda match: match.group() + INVISIBLE_SPACE, line)


def ticket_title(result: TriageResult) -> str:
    return make_inert(result.title, MAX_TITLE_CHARS) or "Bug report without a title"


def ticket_body(result: TriageResult) -> str:
    parts = [_text(result.summary), _facts(result.severity, result.team)]
    if result.causes:
        parts.append(_section("Likely causes", [cause.text for cause in result.causes]))
    if result.actions:
        parts.append(_section("Next steps", result.actions))
    if result.evidence:
        quotes = "\n\n".join(
            f"> {make_inert(item.quote, MAX_QUOTE_CHARS)}" for item in result.evidence
        )
        parts.append(f"Quotes from the report:\n\n{quotes}")
    return "\n\n".join(part for part in parts if part)


def comment_body(result: TriageResult) -> str:
    return f"Another report describes the same problem.\n\n{ticket_body(result)}"


def alert_body(result: TriageResult) -> str:
    return (
        "This needs attention soon.\n\n"
        f"{_facts(result.severity, result.team)}\n\n{_text(result.summary)}"
    )


def _facts(severity: Severity, team: TeamRef | None) -> str:
    return (
        f"Severity: {severity.value}. {_text(severity.reason)}\n"
        f"Team: {_text(team.name) if team else 'not known yet'}"
    )


def _section(title: str, items: list[str]) -> str:
    return "\n".join([f"{title}:", "", *(f"- {_text(item)}" for item in items)])


def _text(text: str) -> str:
    return make_inert(text, MAX_TEXT_CHARS)
