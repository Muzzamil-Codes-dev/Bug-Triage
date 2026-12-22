"""The floor to beat: a triage made of keyword rules, without any model.

The rules were written from the severity policy in docs/evaluation.md, not by
trying words until the score went up. Please keep it that way.
"""

import re

from evaluation.clients import Outcome, Prediction

# The first severity with a matching word wins, so the order matters.
SEVERITY_WORDS = {
    "critical": ("every customer", "all customers", "nobody can", "data loss", "deleted", "breach", "security"),
    "high": ("cannot", "can't", "fails", "failing", "http 500", "charged", "sign in", "log in"),
    "low": ("typo", "spelling", "colour", "color", "alignment", "cosmetic", "dark mode"),
}
TEAM_WORDS = {
    "payments": ("payment", "checkout", "charge", "invoice", "refund"),
    "identity": ("sign in", "sign-in", "log in", "login", "password", "account", "auth"),
    "mobile": ("android", "ios", "iphone", "app crashes"),
    "search": ("search",),
    "notifications": ("email", "mail", "notification"),
    "orders": ("order", "parcel", "delivery", "shipment"),
    "data": ("report", "export", "analytics"),
    "platform": ("server", "backup", "memory", "disk", "kubernetes"),
    "storefront": ("page", "button", "website", "browser"),
}
# Names such as order-api or PaymentGatewayClient.
COMPONENT = re.compile(r"\b(?:[a-z]+-(?:api|service|sender|portal|runner)|(?:[A-Z][a-z]+){2,})\b")
DUPLICATE_OVERLAP = 0.2


class BaselineClient:
    def __init__(self):
        self.earlier: dict[str, set[str]] = {}

    def check_ready(self) -> None:
        pass

    def triage(self, case_id: str, report: str) -> Outcome:
        text = report.lower()
        words = set(re.findall(r"\w{4,}", text))
        duplicates = [
            earlier_id for earlier_id, earlier in self.earlier.items() if word_overlap(words, earlier) >= DUPLICATE_OVERLAP
        ]
        self.earlier[case_id] = words

        severity = next(
            (level for level, keywords in SEVERITY_WORDS.items() if any(word in text for word in keywords)), "medium"
        )
        mentions = {team: sum(text.count(word) for word in keywords) for team, keywords in TEAM_WORDS.items()}
        team = max(mentions, key=mentions.get)
        return Outcome(
            prediction=Prediction(
                severity=severity,
                team=team if mentions[team] else None,
                components=sorted(set(COMPONENT.findall(report))),
                duplicates=duplicates,
            )
        )


def word_overlap(first: set[str], second: set[str]) -> float:
    """Shared words as a part of all words in both reports."""
    everything = first | second
    return len(first & second) / len(everything) if everything else 0.0
