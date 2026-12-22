"""The two statistics the report needs."""

from math import comb, sqrt

Z_95 = 1.959964


def wilson_interval(hits: int, total: int) -> tuple[float, float] | None:
    """95% confidence interval for a rate. Works for small samples and for 0% and 100%."""
    if total == 0:
        return None
    rate = hits / total
    centre = rate + Z_95**2 / (2 * total)
    margin = Z_95 * sqrt(rate * (1 - rate) / total + Z_95**2 / (4 * total**2))
    scale = 1 + Z_95**2 / total
    return max(0.0, (centre - margin) / scale), min(1.0, (centre + margin) / scale)


def mcnemar_exact(only_first: int, only_second: int) -> float:
    """Two-sided p-value for two versions judged on the same reports.

    Only reports where exactly one version was right say anything about the
    difference. If the versions were equally good, each of those would be a
    fair coin flip.
    """
    flips = only_first + only_second
    smaller = min(only_first, only_second)
    tail = sum(comb(flips, k) for k in range(smaller + 1)) / 2**flips
    return min(1.0, 2 * tail)
