import pytest

from evaluation.stats import mcnemar_exact, wilson_interval


def test_wilson_interval_matches_published_values():
    assert wilson_interval(5, 10) == pytest.approx((0.2366, 0.7634), abs=1e-4)
    assert wilson_interval(0, 10) == pytest.approx((0.0, 0.2775), abs=1e-4)
    assert wilson_interval(10, 10) == pytest.approx((0.7225, 1.0), abs=1e-4)


def test_wilson_interval_without_any_cases():
    assert wilson_interval(0, 0) is None


def test_mcnemar_counts_only_reports_where_the_versions_differ():
    # 2 * (1 + 10) / 2**10, the two-sided binomial test for 1 against 9.
    assert mcnemar_exact(1, 9) == pytest.approx(0.021484375)
    assert mcnemar_exact(9, 1) == mcnemar_exact(1, 9)


def test_mcnemar_finds_no_difference_when_there_is_none():
    assert mcnemar_exact(0, 0) == 1.0
    assert mcnemar_exact(4, 4) == 1.0
