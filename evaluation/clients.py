"""Sends one report to the app over HTTP and puts the answer in a common shape."""

import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass

POLL_SECONDS = 0.25

# The app always runs on this machine, so ignore any proxy set in the environment.
_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))


@dataclass
class Prediction:
    """What a version concluded. None means that the version has no such field."""

    severity: str | None
    team: str | None
    components: list[str]
    # What the app states as its own view. Forbidden claims are looked for here.
    conclusions: str | None = None
    # Everything a reader would see. Required facts are looked for here.
    full_text: str | None = None
    # Exact quotes from the report.
    quotes: list[str] | None = None
    # Ids of earlier labelled reports.
    duplicates: list[str] | None = None


@dataclass
class Outcome:
    """Exactly one of the two is set."""

    prediction: Prediction | None = None
    error: str | None = None


class AppNotReady(Exception):
    pass


def send(method: str, url: str, body: dict | None = None, timeout: float = 30) -> tuple[int, dict]:
    """Status code and JSON body. A body that is not JSON comes back as {}."""
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(url, data, {"Content-Type": "application/json"}, method=method)
    try:
        with _opener.open(request, timeout=timeout) as response:
            status, payload = response.status, response.read()
    except urllib.error.HTTPError as error:
        status, payload = error.code, error.read()
    except urllib.error.URLError as error:
        if isinstance(error.reason, TimeoutError):
            raise TimeoutError from error
        raise
    try:
        parsed = json.loads(payload)
    except ValueError:
        parsed = {}
    return status, parsed if isinstance(parsed, dict) else {}


def check_health(url: str) -> None:
    try:
        status, _ = send("GET", f"{url}/healthz")
    except OSError as error:
        raise AppNotReady(f"No app answers at {url}.") from error
    if status != 200:
        raise AppNotReady(f"{url}/healthz answered {status}.")


class LegacyClient:
    """The version at commit abe9eeb. One request blocks until the triage is done."""

    def __init__(self, url: str, timeout: float):
        self.url = url.rstrip("/")
        self.timeout = timeout

    def check_ready(self) -> None:
        check_health(self.url)

    def triage(self, case_id: str, report: str) -> Outcome:
        status, body = send("POST", f"{self.url}/bug-triage", {"bug_report": report}, self.timeout)
        if status != 200:
            return Outcome(error=f"HTTP {status}")
        return Outcome(prediction=read_legacy_result(body["triage_result"]))


def read_legacy_result(result: dict) -> Prediction:
    conclusions = result["probable_causes"] + result["recommended_actions"]
    return Prediction(
        severity=result["severity"].lower(),
        team=result["recommended_team"],
        components=result["affected_component"],
        conclusions="\n".join(conclusions),
        full_text="\n".join([*conclusions, *result["evidence_summary"], result["uncertainty"]]),
        # Its evidence is a summary in its own words, and it has no saved
        # reports to compare with, so quotes and duplicates stay None.
    )


class V1Client:
    """The /api/v1 version. Creates a triage, then polls until it is finished."""

    def __init__(self, url: str, timeout: float):
        self.url = url.rstrip("/")
        self.timeout = timeout
        self.case_ids: dict[str, str] = {}  # the app's triage id -> our report id

    def check_ready(self) -> None:
        check_health(self.url)
        status, body = send("GET", f"{self.url}/api/v1/triages?limit=1")
        if status != 200:
            raise AppNotReady(f"GET /api/v1/triages answered {status}.")
        if body.get("items"):
            # Old triages would show up as duplicates and change the results.
            raise AppNotReady("The app already holds triages. Start it with an empty database.")

    def triage(self, case_id: str, report: str) -> Outcome:
        deadline = time.monotonic() + self.timeout
        status, triage = send("POST", f"{self.url}/api/v1/triages", {"report": report})
        if status != 202:
            return Outcome(error=f"HTTP {status}")
        url = f"{self.url}/api/v1/triages/{triage['id']}"
        self.case_ids[triage["id"]] = case_id

        while triage["status"] in ("queued", "running"):
            if time.monotonic() > deadline:
                raise TimeoutError
            time.sleep(POLL_SECONDS)
            status, triage = send("GET", url)
            if status != 200:
                return Outcome(error=f"HTTP {status} while polling")

        if triage["status"] != "awaiting_review":
            code = (triage.get("error") or {}).get("code", "no code")
            return Outcome(error=f"{triage['status']}: {code}")
        return Outcome(prediction=self.read_result(triage["result"]))

    def read_result(self, result: dict) -> Prediction:
        severity, team = result["severity"], result["team"]
        quotes = [item["quote"] for item in result["evidence"]]
        conclusions = [
            result["title"],
            result["summary"],
            severity["reason"],
            *(cause["text"] for cause in result["causes"]),
            *result["actions"],
        ]
        return Prediction(
            severity=severity["value"],
            # The new version may say that the report does not show a team.
            team=team["name"] if team else None,
            components=result["components"],
            conclusions="\n".join(conclusions),
            full_text="\n".join([*conclusions, *quotes, *result["open_questions"]]),
            quotes=quotes,
            duplicates=[self.case_ids.get(item["id"], item["id"]) for item in result["duplicates"]],
        )
