"""Turns saved results into Markdown."""

from dataclasses import dataclass

from evaluation.clients import Prediction
from evaluation.dataset import LabelledReport, load_reports, load_teams, text_hash
from evaluation.scoring import (
    Rate,
    ReportScore,
    mean_component_overlap,
    median_and_slowest,
    score_report,
    summarise,
)
from evaluation.stats import mcnemar_exact, wilson_interval

UNREVIEWED = "**Draft numbers.** {count} of {total} labels were written by an AI agent and not checked by a person. Do not quote these results."
INTERVAL_NOTE = (
    "The 95% intervals treat every item as independent. Facts, quotes and duplicates from the same report "
    "are not, so their real uncertainty is larger."
)


@dataclass
class ScoredRun:
    run: dict
    labels: list[LabelledReport]
    scores: list[ReportScore]


def score_run(run: dict) -> ScoredRun:
    """Scores the saved answers against the labels as they are now.

    Labels may change after a run, because scoring again is free. The text of a
    report may not, because the app answered the old text.
    """
    labels = {label.id: label for label in load_reports()}
    teams = load_teams()
    used, scores = [], []
    for case in run["cases"]:
        label = labels.get(case["id"])
        if label is None or text_hash(label.report) != case["report_hash"]:
            raise ValueError(f"Report {case['id']} changed after this run, so the run cannot be scored.")
        prediction = Prediction(**case["prediction"]) if case["prediction"] else None
        used.append(label)
        scores.append(score_report(label, prediction, teams))
    return ScoredRun(run, used, scores)


def run_report(run: dict) -> str:
    scored = score_run(run)
    lines = [f"# Results: {run['version']} on the {run['split']} part", ""]
    lines += _warnings([scored])
    lines += _run_facts(run)
    lines += ["## Quality", "", "| Measure | Result | 95% interval |", "|---|---|---|"]
    for name, rate in summarise(scored.scores, run["version"]).items():
        lines.append(f"| {name} | {_rate(rate)} | {_interval(rate)} |")
    lines.append(f"| Component overlap (mean F1) | {_number(mean_component_overlap(scored.scores))} | |")
    lines += ["", INTERVAL_NOTE, "", "## Cost and time", "", "| Measure | Result |", "|---|---|"]
    lines += [f"| {name} | {value} |" for name, value in _usage(run).items()]
    lines += ["", "## Every report with a problem", ""]
    lines += _problems(scored)
    return "\n".join(lines) + "\n"


def compare_report(first: dict, second: dict) -> str:
    """Compares two runs on the reports that both of them finished."""
    if first["split"] != second["split"]:
        raise ValueError("The two runs used different parts of the data.")
    runs = [score_run(first), score_run(second)]
    shared = {s.id for s in runs[0].scores} & {s.id for s in runs[1].scores}
    names = [run["version"] for run in (first, second)]

    lines = [f"# {names[0]} against {names[1]} on the {first['split']} part", ""]
    lines += _warnings(runs)
    if first["model"] != second["model"]:
        lines += [f"**Different models:** {first['model']} and {second['model']}.", ""]
    lines += [f"Paired on {len(shared)} reports that both runs finished.", ""]
    for run in (first, second):
        lines += _run_facts(run)

    pairs = [sorted((s for s in run.scores if s.id in shared), key=lambda s: s.id) for run in runs]
    lines += [
        "## Fair to compare",
        "",
        "Both versions had to answer these. p is from an exact McNemar test.",
        "",
        f"| Measure | {names[0]} | {names[1]} | Only {names[0]} right | Only {names[1]} right | p |",
        "|---|---|---|---|---|---|",
    ]
    rates = [summarise(pair, name) for pair, name in zip(pairs, names, strict=True)]
    paired = {
        "Failed triages": lambda score: not score.failed,
        "Severity exact": lambda score: score.severity_exact,
        "Severity within range": lambda score: score.severity_in_range,
        "Team": lambda score: score.team,
    }
    for name, was_right in paired.items():
        outcomes = [(was_right(a), was_right(b)) for a, b in zip(*pairs, strict=True)]
        only_first = sum(a is True and b is False for a, b in outcomes)
        only_second = sum(a is False and b is True for a, b in outcomes)
        lines.append(
            f"| {name} | {_rate(rates[0][name])} | {_rate(rates[1][name])} "
            f"| {only_first} | {only_second} | {mcnemar_exact(only_first, only_second):.3f} |"
        )
    overlaps = [_number(mean_component_overlap(pair)) for pair in pairs]
    lines.append(f"| Component overlap (mean F1) | {overlaps[0]} | {overlaps[1]} | | | |")

    lines += [
        "",
        "## Read with care or not comparable",
        "",
        "The versions return different kinds of text here. See docs/evaluation.md.",
        "",
        f"| Measure | {names[0]} | {names[1]} |",
        "|---|---|---|",
    ]
    lines += [f"| {n} | {_rate(rates[0][n])} | {_rate(rates[1][n])} |" for n in rates[0] if n not in paired]

    lines += ["", "## Cost and time", "", f"| Measure | {names[0]} | {names[1]} |", "|---|---|---|"]
    usage = [_usage(first, shared), _usage(second, shared)]
    lines += [f"| {name} | {usage[0][name]} | {usage[1][name]} |" for name in usage[0]]
    for run, name in zip(runs, names, strict=True):
        lines += ["", f"## Every {name} report with a problem", "", *_problems(run)]
    return "\n".join(lines) + "\n"


def _warnings(runs: list[ScoredRun]) -> list[str]:
    lines = []
    labels = {label.id: label for run in runs for label in run.labels}
    unreviewed = sum(not label.reviewed for label in labels.values())
    if unreviewed:
        lines += [UNREVIEWED.format(count=unreviewed, total=len(labels)), ""]
    for scored in runs:
        if scored.run["stopped_because"]:
            lines += [f"**The {scored.run['version']} run is incomplete.** {scored.run['stopped_because']}", ""]
    return lines


def _run_facts(run: dict) -> list[str]:
    return [
        f"- Version: {run['version']}, model: {run['model'] or 'none'}",
        f"- App commit: {run['app_commit'] or 'none'}",
        f"- Evaluation commit: {run['evaluation_commit']}",
        f"- Dataset: {run['dataset_hash']} at the time of the run",
        f"- Started: {run['started_at']}, reports finished: {len(run['cases'])}",
        "",
    ]


def _usage(run: dict, only_ids: set[str] | None = None) -> dict[str, str]:
    cases = [case for case in run["cases"] if only_ids is None or case["id"] in only_ids]
    if not cases:
        return {"Reports": "0"}
    usage = [case["usage"] for case in cases]
    timing = median_and_slowest([case["seconds"] for case in cases])
    calls = sum(u["calls"] for u in usage)
    return {
        "Reports": str(len(cases)),
        "Model calls": f"{calls} ({calls / len(cases):.1f} per report)",
        "Failed model calls": str(sum(u["failed_calls"] for u in usage)),
        "Answers cut off by the length limit": str(sum(u["cut_off_answers"] for u in usage)),
        "Input tokens": f"{sum(u['input_tokens'] for u in usage):,}",
        "Output tokens": f"{sum(u['output_tokens'] for u in usage):,}",
        "Cost at the given prices": f"${sum(u['cost'] for u in usage):.4f}",
        "Median time per report": f"{timing[0]:.2f} s",
        "Slowest report": f"{timing[1]:.2f} s",
    }


def _problems(scored: ScoredRun) -> list[str]:
    errors = {case["id"]: case["error"] for case in scored.run["cases"]}
    lines = []
    for label, score in zip(scored.labels, scored.scores, strict=True):
        if score.problems:
            error = f" ({errors[score.id]})" if errors[score.id] else ""
            lines.append(f"- **{score.id}** ({label.kind}){error}")
            lines += [f"  - {problem}" for problem in score.problems]
    return lines or ["None."]


def _rate(rate: Rate | None) -> str:
    if rate is None:
        return "not scored"
    return f"{rate.hits}/{rate.total} ({rate.hits / rate.total:.0%})" if rate.total else "0/0 (no cases)"


def _interval(rate: Rate | None) -> str:
    interval = wilson_interval(rate.hits, rate.total) if rate else None
    return f"{interval[0]:.0%} to {interval[1]:.0%}" if interval else ""


def _number(value: float | None) -> str:
    return "no cases" if value is None else f"{value:.2f}"
