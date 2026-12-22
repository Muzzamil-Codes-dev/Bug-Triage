"""Written rules that code applies, so the model cannot bend them.

The model only reports facts: what happened, to how many people, and whether
there is a way around it. Which severity follows from those facts is decided by
SEVERITY_RULES, where the first rule that matches wins.
"""

from dataclasses import dataclass
from typing import Literal

from bug_triage.triage.models import Severity, SeverityValue, Team

Effect = Literal[
    "security_breach",
    "data_lost",
    "core_flow_broken",
    "other_function_broken",
    "minor",
    "unknown",
]
Scope = Literal["most_users", "some_users", "unknown"]
Workaround = Literal["yes", "no", "unknown"]

CORE_FLOWS = "sign in, search, checkout, payment and orders"


@dataclass(frozen=True)
class ImpactFacts:
    effect: Effect
    scope: Scope
    workaround: Workaround


@dataclass(frozen=True)
class SeverityRule:
    """Matches the effect, and the scope and workaround where they are set."""

    severity: SeverityValue
    reason: str
    effect: Effect
    scope: Scope | None = None
    workaround: Workaround | None = None

    def matches(self, facts: ImpactFacts) -> bool:
        return (
            facts.effect == self.effect
            and self.scope in (None, facts.scope)
            and self.workaround in (None, facts.workaround)
        )


SEVERITY_RULES = (
    SeverityRule("critical", "This is a security breach.", "security_breach"),
    SeverityRule("critical", "Data is lost for most users.", "data_lost", "most_users"),
    SeverityRule(
        "critical",
        "A core flow is broken for most users.",
        "core_flow_broken",
        "most_users",
    ),
    SeverityRule("high", "Data is lost, but not for most users.", "data_lost"),
    SeverityRule("high", "A core flow is broken for some users.", "core_flow_broken"),
    SeverityRule(
        "medium",
        "Something is broken, but there is a workaround.",
        "other_function_broken",
        workaround="yes",
    ),
    SeverityRule(
        "medium",
        "Something is broken outside the core flows.",
        "other_function_broken",
    ),
    SeverityRule("low", "The problem is cosmetic or minor.", "minor"),
    SeverityRule(
        "medium",
        "The report does not show the impact, so a person should judge it.",
        "unknown",
    ),
)

SEVERITY_DESCRIPTIONS: dict[SeverityValue, str] = {
    "critical": "A core flow or data is lost for most users, or a security breach.",
    "high": "A core flow is broken for some users.",
    "medium": "Something is broken, but there is a workaround or it is not a core flow.",
    "low": "Cosmetic or minor.",
}


def decide_severity(facts: ImpactFacts) -> Severity:
    # The rules cover every effect, so one always matches. A test checks this.
    rule = next(rule for rule in SEVERITY_RULES if rule.matches(facts))
    return Severity(value=rule.severity, reason=rule.reason)


# The teams a bug can go to. TEAMS_FILE replaces this list.
DEFAULT_TEAMS = (
    Team(
        id="payments",
        name="Payments",
        description="Checkout, charges, refunds and payment providers.",
    ),
    Team(
        id="identity",
        name="Identity",
        description="Sign-up, sign in, passwords, sessions and permissions.",
    ),
    Team(
        id="storefront",
        name="Storefront",
        description="The website: pages, layout, cart and browser problems.",
    ),
    Team(
        id="mobile",
        name="Mobile",
        description="The iOS and Android apps.",
    ),
    Team(
        id="orders",
        name="Orders",
        description="Placed orders, order history, shipping and returns.",
    ),
    Team(
        id="search",
        name="Search",
        description="Search results, filters, ranking and the search index.",
    ),
    Team(
        id="notifications",
        name="Notifications",
        description="Emails, text messages and push messages.",
    ),
    Team(
        id="data",
        name="Data",
        description="Reports, exports, analytics and data pipelines.",
    ),
    Team(
        id="platform",
        name="Platform",
        description="Servers, databases, queues, deployments and networking.",
    ),
)


def find_team(teams: tuple[Team, ...], team_id: str | None) -> Team | None:
    return next((team for team in teams if team.id == team_id), None)
