"""Written rules that code applies, so the model cannot bend them.

The model only reports facts (how bad, how many people, where). Which severity
follows from those facts is decided by SEVERITY_RULES: the first rule that
matches wins.
"""

from dataclasses import dataclass
from typing import Literal

from bug_triage.triage.models import Severity, SeverityValue, Team

Effect = Literal[
    "data_loss_or_security",
    "core_function_broken",
    "other_function_broken",
    "minor",
    "unknown",
]
Scope = Literal["everyone", "many", "few", "unknown"]
Environment = Literal["production", "not_production", "unknown"]
Workaround = Literal["yes", "no", "unknown"]


@dataclass(frozen=True)
class ImpactFacts:
    effect: Effect
    scope: Scope
    environment: Environment
    workaround: Workaround


@dataclass(frozen=True)
class SeverityRule:
    """Matches when every condition that is set contains the reported fact."""

    severity: SeverityValue
    reason: str
    effect: tuple[Effect, ...] = ()
    scope: tuple[Scope, ...] = ()
    environment: tuple[Environment, ...] = ()
    workaround: tuple[Workaround, ...] = ()

    def matches(self, facts: ImpactFacts) -> bool:
        return (
            (not self.effect or facts.effect in self.effect)
            and (not self.scope or facts.scope in self.scope)
            and (not self.environment or facts.environment in self.environment)
            and (not self.workaround or facts.workaround in self.workaround)
        )


SEVERITY_RULES = (
    SeverityRule(
        "low",
        "The problem is cosmetic or a small inconvenience.",
        effect=("minor",),
    ),
    SeverityRule(
        "medium",
        "The impact is not clear from the report, so a person should judge it.",
        effect=("unknown",),
    ),
    SeverityRule(
        "medium",
        "Something is broken, but only outside production.",
        environment=("not_production",),
    ),
    SeverityRule(
        "critical",
        "Data is lost or exposed.",
        effect=("data_loss_or_security",),
    ),
    SeverityRule(
        "critical",
        "A core function is broken for everyone.",
        effect=("core_function_broken",),
        scope=("everyone",),
    ),
    SeverityRule(
        "medium",
        "A core function is broken for a few people, and there is a workaround.",
        effect=("core_function_broken",),
        scope=("few",),
        workaround=("yes",),
    ),
    SeverityRule(
        "high",
        "A core function is broken for some users.",
        effect=("core_function_broken",),
    ),
    SeverityRule(
        "high",
        "A function is broken for many people, and there is no workaround.",
        effect=("other_function_broken",),
        scope=("everyone", "many"),
        workaround=("no",),
    ),
    SeverityRule(
        "medium",
        "A function that is not a core one is broken.",
        effect=("other_function_broken",),
    ),
)

SEVERITY_DESCRIPTIONS: dict[SeverityValue, str] = {
    "critical": "Data is lost or exposed, or a core function is broken for everyone.",
    "high": "A core function is broken for some users, or another function is "
    "broken for many with no workaround.",
    "medium": "Something is broken with limited reach, or the impact is not clear.",
    "low": "Cosmetic, or a small inconvenience.",
}


def decide_severity(facts: ImpactFacts) -> Severity:
    # The rules cover every effect, so one always matches. A test checks this.
    rule = next(rule for rule in SEVERITY_RULES if rule.matches(facts))
    return Severity(value=rule.severity, reason=rule.reason)


FALLBACK_TEAM = Team(
    id="triage",
    name="Triage desk",
    description="Takes reports that no other team clearly owns.",
)

DEFAULT_TEAMS = (
    Team(
        id="payments",
        name="Payments",
        description="Checkout, orders, refunds and payment providers.",
    ),
    Team(
        id="accounts",
        name="Accounts",
        description="Sign-up, login, passwords, sessions and permissions.",
    ),
    Team(
        id="web",
        name="Web",
        description="Pages, layout and anything that goes wrong in the browser.",
    ),
    Team(
        id="platform",
        name="Platform",
        description="Servers, databases, queues, deployments and networking.",
    ),
    FALLBACK_TEAM,
)


def with_fallback_team(teams: tuple[Team, ...]) -> tuple[Team, ...]:
    """Make sure there is always a team to fall back on."""
    if any(team.id == FALLBACK_TEAM.id for team in teams):
        return teams
    return (*teams, FALLBACK_TEAM)


def find_team(teams: tuple[Team, ...], team_id: str) -> Team | None:
    return next((team for team in teams if team.id == team_id), None)
