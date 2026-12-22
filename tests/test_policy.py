from itertools import product
from typing import get_args

import pytest

from bug_triage.triage.models import SeverityValue, Team
from bug_triage.triage.policy import (
    FALLBACK_TEAM,
    SEVERITY_DESCRIPTIONS,
    SEVERITY_RULES,
    Effect,
    Environment,
    ImpactFacts,
    Scope,
    Workaround,
    decide_severity,
    with_fallback_team,
)

ALL_FACTS = [
    ImpactFacts(*values)
    for values in product(*map(get_args, (Effect, Scope, Environment, Workaround)))
]


@pytest.mark.parametrize(
    ("effect", "scope", "environment", "workaround", "expected"),
    [
        ("data_loss_or_security", "few", "unknown", "unknown", "critical"),
        ("core_function_broken", "everyone", "production", "yes", "critical"),
        ("core_function_broken", "many", "production", "unknown", "high"),
        ("core_function_broken", "few", "production", "yes", "medium"),
        ("core_function_broken", "everyone", "not_production", "no", "medium"),
        ("other_function_broken", "many", "production", "no", "high"),
        ("other_function_broken", "many", "production", "yes", "medium"),
        ("minor", "everyone", "production", "no", "low"),
        ("unknown", "everyone", "production", "no", "medium"),
    ],
)
def test_policy(effect, scope, environment, workaround, expected):
    severity = decide_severity(ImpactFacts(effect, scope, environment, workaround))

    assert severity.value == expected
    assert severity.reason


def test_every_combination_has_a_rule_and_every_rule_is_used():
    used = {
        next(rule for rule in SEVERITY_RULES if rule.matches(facts)) for facts in ALL_FACTS
    }

    assert used == set(SEVERITY_RULES)


def test_every_severity_is_described():
    assert tuple(SEVERITY_DESCRIPTIONS) == get_args(SeverityValue)


def test_own_team_list_always_gets_a_fallback():
    own = Team(id="games", name="Games", description="The games.")

    assert with_fallback_team((own,)) == (own, FALLBACK_TEAM)
    assert with_fallback_team((FALLBACK_TEAM,)) == (FALLBACK_TEAM,)
