from itertools import product
from typing import get_args

import pytest

from bug_triage.triage.models import SeverityValue
from bug_triage.triage.policy import (
    DEFAULT_TEAMS,
    SEVERITY_DESCRIPTIONS,
    SEVERITY_RULES,
    Effect,
    ImpactFacts,
    Scope,
    Workaround,
    decide_severity,
)

ALL_FACTS = [
    ImpactFacts(*values)
    for values in product(*map(get_args, (Effect, Scope, Workaround)))
]


@pytest.mark.parametrize(
    ("effect", "scope", "workaround", "expected"),
    [
        ("security_breach", "unknown", "unknown", "critical"),
        ("data_lost", "most_users", "unknown", "critical"),
        ("data_lost", "some_users", "unknown", "high"),
        ("core_flow_broken", "most_users", "yes", "critical"),
        ("core_flow_broken", "some_users", "yes", "high"),
        ("core_flow_broken", "unknown", "unknown", "high"),
        ("other_function_broken", "most_users", "yes", "medium"),
        ("other_function_broken", "most_users", "no", "medium"),
        ("minor", "most_users", "no", "low"),
        ("unknown", "most_users", "no", "medium"),
    ],
)
def test_policy(effect, scope, workaround, expected):
    severity = decide_severity(ImpactFacts(effect, scope, workaround))

    assert severity.value == expected
    assert severity.reason


def test_every_combination_has_a_rule_and_every_rule_is_used():
    used = {
        next(rule for rule in SEVERITY_RULES if rule.matches(facts)) for facts in ALL_FACTS
    }

    assert used == set(SEVERITY_RULES)


def test_every_severity_is_described():
    assert tuple(SEVERITY_DESCRIPTIONS) == get_args(SeverityValue)


def test_team_ids_are_unique():
    ids = [team.id for team in DEFAULT_TEAMS]

    assert len(ids) == len(set(ids)) == 9
