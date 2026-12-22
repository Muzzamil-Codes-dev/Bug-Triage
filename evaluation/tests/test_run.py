"""The whole path: fake app -> proxy -> fake model, with no real model anywhere."""

import json
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from evaluation import run as cli
from evaluation.clients import V1Client
from evaluation.dataset import load_reports
from evaluation.fake_upstream import FakeUpstream

PROXY_PORT = 8194
UPSTREAM_PORT = 8195
APP_PORT = 8196
CALLS_PER_REPORT = 2

LEGACY_RESULT = {
    "severity": "High",
    "affected_component": ["order-api"],
    "probable_causes": ["A migration did not run."],
    "duplicate_candidates": [],
    "recommended_team": "Orders Team",
    "recommended_actions": ["Run the migration."],
    "confidence": 0.8,
    "evidence_summary": ["order_line_v2 is missing since 2.31.0"],
    "uncertainty": "None.",
}


def v1_result(report: str, duplicates: list[dict]) -> dict:
    return {
        "title": "Orders fail",
        "summary": "Nobody can order.",
        "severity": {"value": "critical", "reason": "A core flow is down."},
        "team": {"id": "orders", "name": "Orders"},
        "components": ["order-api"],
        "causes": [{"text": "A migration did not run.", "evidence_ids": ["e1"]}],
        "actions": ["Run the migration."],
        "evidence": [{"id": "e1", "quote": report.split()[0], "start": 0, "end": 1, "supports": "impact"}],
        "dropped_evidence": 0,
        "duplicates": duplicates,
        "open_questions": [],
        "corrected_fields": [],
    }


@pytest.fixture(autouse=True)
def poll_quickly(monkeypatch):
    monkeypatch.setattr("evaluation.clients.POLL_SECONDS", 0.01)


class FakeApp(BaseHTTPRequestHandler):
    """Answers like both versions. Each report makes a few calls through the proxy."""

    server: "FakeAppServer"

    def do_GET(self):
        triages = self.server.triages
        if self.path == "/healthz":
            self._answer(200, {"status": "ok"})
        elif "?" in self.path:
            self._answer(200, {"items": list(triages.values())[-1:], "next_cursor": None})
        else:
            self._answer(200, triages[self.path.split("/")[-1]])

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        works = all(self._ask_model() for _ in range(self.server.calls))
        if self.path == "/bug-triage":
            self._answer(200, {"triage_result": LEGACY_RESULT}) if works else self._answer(500, {})
            return
        # Claims that every report is a duplicate of the one before it.
        triages = self.server.triages
        earlier = [{"id": list(triages)[-1], "title": "", "reason": ""}] if triages else []
        new_id = f"tri_{len(triages)}"
        finished = {"status": "awaiting_review", "result": v1_result(body["report"], earlier), "error": None}
        failed = {"status": "failed", "result": None, "error": {"code": "model_unavailable", "message": "x"}}
        triages[new_id] = {"id": new_id} | (finished if works else failed)
        self._answer(202, {"id": new_id, "status": "queued", "result": None, "error": None})

    def _ask_model(self) -> bool:
        body = json.dumps({"model": "test-model", "messages": []}).encode()
        try:
            with urlopen(Request(f"http://127.0.0.1:{PROXY_PORT}/v1/chat/completions", body)) as response:
                return response.status == 200
        except HTTPError:
            return False

    def _answer(self, status: int, body: dict) -> None:
        payload = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, format, *args):
        pass


class FakeAppServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, calls: int):
        super().__init__(("127.0.0.1", APP_PORT), FakeApp)
        self.calls = calls
        self.triages: dict[str, dict] = {}


@contextmanager
def fake_servers(calls: int = CALLS_PER_REPORT, model_status: int = 200):
    servers = [FakeAppServer(calls), FakeUpstream(UPSTREAM_PORT, status=model_status)]
    for server in servers:
        threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
    try:
        yield servers
    finally:
        for server in servers:
            server.shutdown()
            server.server_close()


def arguments(version: str, results, mode="--allow-paid-calls", max_calls=1000, max_cost=1) -> list[str]:
    text = (
        f"app --version {version} --split dev --model test-model --input-price 1 --output-price 1 "
        f"--max-calls {max_calls} --max-cost {max_cost} --app-url http://127.0.0.1:{APP_PORT} --app-dir . "
        f"--proxy-port {PROXY_PORT} --upstream http://127.0.0.1:{UPSTREAM_PORT}/v1 {mode}"
    )
    return [*text.split(), "--results", str(results)]


def saved(results, version: str) -> dict:
    return json.loads((results / f"{version}-dev.json").read_text())


def test_both_versions_and_their_comparison(tmp_path, capsys):
    reports = load_reports("dev")
    for version in ("legacy", "v1"):
        with fake_servers():
            cli.main(arguments(version, tmp_path))
        run = saved(tmp_path, version)
        assert run["stopped_because"] is None
        assert len(run["cases"]) == len(reports)
        assert run["total_usage"]["calls"] == CALLS_PER_REPORT * len(reports)
        assert len(run["app_commit"]) >= 40

    # The app's own triage ids were translated back to report ids.
    assert saved(tmp_path, "v1")["cases"][1]["prediction"]["duplicates"] == ["R01"]

    capsys.readouterr()
    cli.main(["compare", str(tmp_path / "legacy-dev.json"), str(tmp_path / "v1-dev.json")])
    text = capsys.readouterr().out
    assert "Draft numbers" in text
    assert "Paired on 18 reports" in text
    assert "| Duplicate recall | not scored | 0/3 (0%) |" in text


@pytest.mark.parametrize(
    ("limit", "reason"),
    [({"max_calls": 5}, "Call limit"), ({"max_cost": 0.0045}, "spending limit")],
)
def test_a_limit_stops_the_run_and_keeps_finished_reports(tmp_path, limit, reason):
    with fake_servers() as (_, model), pytest.raises(SystemExit, match="Stopped early"):
        cli.main(arguments("legacy", tmp_path, **limit))

    run = saved(tmp_path, "legacy")
    assert reason in run["stopped_because"]
    assert len(run["cases"]) < 18
    assert run["total_usage"]["calls"] == len(model.requests)
    assert run["total_usage"]["cost"] <= run["limits"]["max_cost"]
    # The report that was cut short is not blamed on the app.
    assert all(case["prediction"] for case in run["cases"])


def test_failed_triages_are_recorded_and_the_run_goes_on(tmp_path):
    with fake_servers(model_status=500):
        cli.main(arguments("v1", tmp_path))

    cases = saved(tmp_path, "v1")["cases"]
    assert len(cases) == 18
    assert {case["error"] for case in cases} == {"failed: model_unavailable"}


def test_stops_when_the_app_does_not_use_the_proxy(tmp_path):
    with fake_servers(calls=0), pytest.raises(SystemExit, match="OPENAI_BASE_URL"):
        cli.main(arguments("legacy", tmp_path))

    assert saved(tmp_path, "legacy")["cases"] == []


def test_v1_must_start_with_an_empty_database(tmp_path):
    with fake_servers() as (app, _), pytest.raises(SystemExit, match="empty database"):
        app.triages["tri_old"] = {"id": "tri_old"}
        cli.main(arguments("v1", tmp_path))


def test_v1_may_leave_the_team_open():
    result = v1_result("Something is slow.", []) | {"team": None}

    prediction = V1Client("http://127.0.0.1", timeout=1).read_result(result)

    assert prediction.team is None


def test_stops_when_no_app_is_running(tmp_path):
    with pytest.raises(SystemExit, match="No app answers"):
        cli.main(arguments("legacy", tmp_path))


def test_dry_run_sends_nothing(tmp_path, capsys):
    # No server is running, so any request would fail.
    cli.main(arguments("legacy", tmp_path, mode="--dry-run"))

    assert "126 to 324" in capsys.readouterr().out
    assert list(tmp_path.iterdir()) == []


def test_a_run_needs_an_explicit_mode_and_prices(tmp_path):
    with pytest.raises(SystemExit):
        cli.main(arguments("legacy", tmp_path, mode=""))
    without_price = [part for part in arguments("legacy", tmp_path) if part != "--input-price"]
    with pytest.raises(SystemExit):
        cli.main(without_price)


def test_the_test_part_cannot_be_run_twice(tmp_path):
    baseline = ["baseline", "--split", "test", "--results", str(tmp_path)]
    cli.main(baseline)

    with pytest.raises(SystemExit, match="run once"):
        cli.main([*baseline, "--overwrite"])


def test_scoring_a_changed_report_is_refused(tmp_path):
    cli.main(["baseline", "--split", "dev", "--results", str(tmp_path)])
    run = saved(tmp_path, "baseline")
    run["cases"][0]["report_hash"] = "changed"
    (tmp_path / "old.json").write_text(json.dumps(run))

    with pytest.raises(SystemExit, match="changed after this run"):
        cli.main(["report", str(tmp_path / "old.json")])
