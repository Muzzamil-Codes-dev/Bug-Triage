"""Command line for the evaluation. docs/evaluation.md shows how to use it.

uv run python -m evaluation.run baseline --split dev
uv run python -m evaluation.run app --help
uv run python -m evaluation.run report evaluation/results/baseline-dev.json
uv run python -m evaluation.run compare first.json second.json
"""

import argparse
import json
import subprocess
import sys
import time
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

from evaluation.baseline import BaselineClient
from evaluation.clients import AppNotReady, LegacyClient, V1Client
from evaluation.dataset import FOLDER, SPLITS, dataset_hash, load_reports, text_hash
from evaluation.estimate import describe
from evaluation.proxy import Limits, Meter, ProxyServer, Usage
from evaluation.report import compare_report, run_report

RESULTS = FOLDER / "results"


def git_commit(folder: Path) -> str:
    def git(*arguments: str) -> str:
        return subprocess.run(["git", "-C", str(folder), *arguments], capture_output=True, text=True, check=True).stdout

    changed = " with uncommitted changes" if git("status", "--porcelain").strip() else ""
    return git("rev-parse", "HEAD").strip() + changed


def run_reports(client, run: dict, output: Path, meter: Meter | None = None) -> dict:
    """Sends the reports one at a time and saves after each, so no paid answer is lost."""
    client.check_ready()
    for label in load_reports(run["split"]):
        if meter:
            meter.start_report()
        started = time.monotonic()
        try:
            outcome = client.triage(label.id, label.report)
            seconds = time.monotonic() - started
            usage = meter.finish_report() if meter else Usage()
        except TimeoutError:
            run["stopped_because"] = f"{label.id} took too long. The app may still be making calls for it."
        except OSError:
            run["stopped_because"] = f"The connection to the app was lost during {label.id}."
        except (KeyError, TypeError, AttributeError):
            run["stopped_because"] = f"The answer for {label.id} does not have the expected fields."

        # A report that the limits cut short says nothing about quality, so it is left out.
        if meter and meter.refusal:
            run["stopped_because"] = f"The proxy refused a call during {label.id}. {meter.refusal}"
        elif meter and not run["stopped_because"] and outcome.prediction and usage.calls == 0:
            run["stopped_because"] = (
                f"{label.id} was answered without a call through the proxy. "
                "Check OPENAI_BASE_URL, and that the response cache is off."
            )
        if not run["stopped_because"]:
            run["cases"].append(
                {
                    "id": label.id,
                    "report_hash": text_hash(label.report),
                    "error": outcome.error,
                    "prediction": asdict(outcome.prediction) if outcome.prediction else None,
                    "seconds": round(seconds, 3),
                    "usage": asdict(usage),
                }
            )
        if meter:
            run["total_usage"] = meter.total_as_dict()
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(run, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        if run["stopped_because"]:
            break
    return run


def new_run(version: str, split: str) -> dict:
    return {
        "version": version,
        "split": split,
        "started_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "evaluation_commit": git_commit(FOLDER),
        "dataset_hash": dataset_hash(),
        "app_commit": None,
        "model": None,
        "limits": None,
        "stopped_because": None,
        "total_usage": None,
        "cases": [],
    }


def output_path(version: str, split: str, results: Path, overwrite: bool) -> Path:
    path = results / f"{version}-{split}.json"
    if path.exists() and split == "test":
        sys.exit(f"{path} exists. The test part is meant to be run once.")
    if path.exists() and not overwrite:
        sys.exit(f"{path} exists. Move it, or add --overwrite.")
    return path


def finish(run: dict, output: Path) -> None:
    text = run_report(run)
    output.with_suffix(".md").write_text(text, encoding="utf-8")
    print(text)
    print(f"Saved {output} and {output.with_suffix('.md')}")
    if run["stopped_because"]:
        sys.exit(f"Stopped early: {run['stopped_because']}")


def baseline_command(options: argparse.Namespace) -> None:
    output = output_path("baseline", options.split, options.results, options.overwrite)
    finish(run_reports(BaselineClient(), new_run("baseline", options.split), output), output)


def app_command(options: argparse.Namespace) -> None:
    limits = Limits(
        model=options.model,
        input_price=options.input_price,
        output_price=options.output_price,
        max_calls=options.max_calls,
        max_cost=options.max_cost,
        max_output_tokens=options.max_output_tokens,
    )
    if options.dry_run:
        print(describe(options.version, load_reports(options.split), limits))
        return

    output = output_path(options.version, options.split, options.results, options.overwrite)
    run = new_run(options.version, options.split) | {
        "app_commit": git_commit(options.app_dir),
        "model": options.model,
        "limits": asdict(limits),
    }
    client = {"legacy": LegacyClient, "v1": V1Client}[options.version](options.app_url, options.timeout)
    meter = Meter(limits)
    with ProxyServer(options.proxy_port, options.upstream, meter):
        run_reports(client, run, output, meter)
    finish(run, output)


def read_run(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(required=True)

    baseline = commands.add_parser("baseline", help="keyword rules, free")
    baseline.set_defaults(command=baseline_command)

    app = commands.add_parser("app", help="a running app, costs money")
    app.set_defaults(command=app_command)
    app.add_argument("--version", choices=["legacy", "v1"], required=True)
    app.add_argument("--model", required=True, help="must be the model the app uses")
    app.add_argument("--input-price", type=float, required=True, help="USD per million input tokens")
    app.add_argument("--output-price", type=float, required=True, help="USD per million output tokens")
    app.add_argument("--max-calls", type=int, required=True)
    app.add_argument("--max-cost", type=float, required=True, help="USD for this run")
    app.add_argument("--max-output-tokens", type=int, default=4000, help="per call, the same for both versions")
    app.add_argument("--app-url", default="http://127.0.0.1:8000")
    app.add_argument("--app-dir", type=Path, help="checkout the app runs from, to record its commit")
    app.add_argument("--proxy-port", type=int, default=8190)
    app.add_argument("--upstream", default="https://api.openai.com/v1")
    app.add_argument("--timeout", type=float, default=600, help="seconds per report")
    mode = app.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true", help="only estimate, send nothing")
    mode.add_argument("--allow-paid-calls", action="store_true", help="really send the reports")

    for command in (baseline, app):
        command.add_argument("--split", choices=SPLITS, required=True)
        command.add_argument("--results", type=Path, default=RESULTS)
        command.add_argument("--overwrite", action="store_true", help="replace a saved dev run")

    report = commands.add_parser("report", help="score a saved run again, free")
    report.add_argument("run", type=Path)
    report.set_defaults(command=lambda options: print(run_report(read_run(options.run))))

    compare = commands.add_parser("compare", help="compare two saved runs, free")
    compare.add_argument("first", type=Path)
    compare.add_argument("second", type=Path)
    compare.set_defaults(
        command=lambda options: print(compare_report(read_run(options.first), read_run(options.second)))
    )
    return parser


def main(arguments: list[str] | None = None) -> None:
    parser = build_parser()
    options = parser.parse_args(arguments)
    if getattr(options, "allow_paid_calls", False) and options.app_dir is None:
        parser.error("--app-dir is required for a real run")
    try:
        options.command(options)
    except (AppNotReady, ValueError) as error:
        sys.exit(str(error))


if __name__ == "__main__":
    main()
