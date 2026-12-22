"""Loads the labelled bug reports and the team names, and checks them."""

import hashlib
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path

FOLDER = Path(__file__).parent
REPORTS_FILE = FOLDER / "reports.toml"
TEAMS_FILE = FOLDER / "teams.toml"

SEVERITIES = ("critical", "high", "medium", "low")
SPLITS = ("dev", "test")


@dataclass(frozen=True)
class LabelledReport:
    id: str
    split: str
    kind: str
    report: str
    severity: str
    severity_ok: list[str]
    components: list[list[str]]
    must_find: list[list[str]]
    must_not_claim: list[str]
    labelled_by: str
    reviewed: bool
    note: str
    team: str | None = None
    duplicate_of: str | None = None


def load_reports(split: str | None = None, path: Path = REPORTS_FILE) -> list[LabelledReport]:
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    reports = [LabelledReport(**entry) for entry in data["reports"]]
    return [report for report in reports if split in (None, report.split)]


def load_teams(path: Path = TEAMS_FILE) -> dict[str, str]:
    """Every accepted team name, simplified, with the label name it stands for."""
    groups = tomllib.loads(path.read_text(encoding="utf-8"))
    return {simplify_team(name): team for team, names in groups.items() for name in names}


def simplify_team(name: str) -> str:
    words = re.findall(r"[a-z0-9]+", name.lower())
    return " ".join(word for word in words if word not in ("team", "squad", "engineering"))


def dataset_hash() -> str:
    """Changes whenever a report, a label or a team name changes."""
    content = REPORTS_FILE.read_bytes() + TEAMS_FILE.read_bytes()
    return hashlib.sha256(content).hexdigest()[:12]


def text_hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:12]
