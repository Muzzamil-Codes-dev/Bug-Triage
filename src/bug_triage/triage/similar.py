"""Choose the words to search past reports with, and drop weak matches."""

import re

from bug_triage.triage.checks import CheckedFacts
from bug_triage.triage.models import Triage

MAX_WORDS = 40
MAX_CANDIDATES = 5
# One or two shared words say little, and each needless candidate costs a call.
MIN_SHARED_WORDS = 3

# Words that most bug reports contain.
_COMMON_TEXT = """
about after all and any are because been before but can cannot could did does
error fails failed for from get gets had has have into its just not now off one
only other our out over problem see seen since some still than that the their
them then there they this title try was were what when where which who will
with would you your
"""
_COMMON_WORDS = frozenset(_COMMON_TEXT.split())


def search_words(checked: CheckedFacts) -> list[str]:
    """The distinct words of the title, the summary and the quotes."""
    texts = [checked.facts.title, checked.facts.summary]
    texts += [item.quote for item in checked.evidence]
    return list(dict.fromkeys(_words(" ".join(texts))))[:MAX_WORDS]


def keep_close(words: list[str], found: list[Triage]) -> list[Triage]:
    """Leave out triages that share too few of the words."""
    needed = min(MIN_SHARED_WORDS, len(words))
    return [
        triage
        for triage in found
        if len(set(words) & set(_words(_searchable_text(triage)))) >= needed
    ]


def _searchable_text(triage: Triage) -> str:
    title_and_summary = (
        f"{triage.result.title} {triage.result.summary} " if triage.result else ""
    )
    return title_and_summary + triage.report


def _words(text: str) -> list[str]:
    return [
        word
        for word in re.findall(r"\w{3,}", text.lower())
        if word not in _COMMON_WORDS and not word.isdigit()
    ]
