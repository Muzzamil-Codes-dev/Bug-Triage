"""Guesses calls, tokens and cost before any money is spent."""

from dataclasses import dataclass

from evaluation.dataset import LabelledReport
from evaluation.proxy import Limits

BYTES_PER_TOKEN = 4  # a common rule of thumb for English


@dataclass(frozen=True)
class Assumptions:
    """Per report, except where it says per call. Low and high case."""

    calls: tuple[int, int]
    # Instructions, answer schema and earlier answers. The report comes on top.
    extra_input_per_call: tuple[int, int]
    output_per_call: tuple[int, int]


# docs/evaluation.md explains where these numbers come from.
ASSUMPTIONS = {
    "legacy": Assumptions(calls=(7, 18), extra_input_per_call=(1200, 2500), output_per_call=(150, 500)),
    "v1": Assumptions(calls=(2, 4), extra_input_per_call=(800, 2500), output_per_call=(150, 500)),
}


@dataclass(frozen=True)
class Estimate:
    calls: int
    input_tokens: int
    output_tokens: int
    cost: float


def estimate(version: str, reports: list[LabelledReport], limits: Limits) -> tuple[Estimate, Estimate]:
    """The low and the high case for one run over these reports."""
    guess = ASSUMPTIONS[version]
    report_tokens = sum(len(report.report.encode()) for report in reports) // BYTES_PER_TOKEN
    cases = []
    for case in (0, 1):
        calls = guess.calls[case] * len(reports)
        input_tokens = calls * guess.extra_input_per_call[case] + guess.calls[case] * report_tokens
        output_tokens = calls * guess.output_per_call[case]
        cases.append(Estimate(calls, input_tokens, output_tokens, limits.cost(input_tokens, output_tokens)))
    return cases[0], cases[1]


def describe(version: str, reports: list[LabelledReport], limits: Limits) -> str:
    low, high = estimate(version, reports, limits)
    lines = [
        f"Estimate for {version} on {len(reports)} reports with {limits.model}. Nothing was sent.",
        f"  calls          {low.calls:,} to {high.calls:,} (limit {limits.max_calls:,})",
        f"  input tokens   {low.input_tokens:,} to {high.input_tokens:,}",
        f"  output tokens  {low.output_tokens:,} to {high.output_tokens:,}",
        f"  cost           ${low.cost:.4f} to ${high.cost:.4f} (limit ${limits.max_cost})",
    ]
    if high.calls > limits.max_calls or high.cost > limits.max_cost:
        lines.append("  The high case passes a limit, so the run could stop early.")
    return "\n".join(lines)
