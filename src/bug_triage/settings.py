"""Everything that can be configured, in one object."""

import json
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

from bug_triage.triage.actions import TrackerName
from bug_triage.triage.models import Team
from bug_triage.triage.policy import DEFAULT_TEAMS

PROJECT_ROOT = Path(__file__).resolve().parents[2]

_REPO = re.compile(r"[\w-]+/(?!\.{1,2}$)[\w.-]+", re.ASCII)


class SettingsError(ValueError):
    """A setting is missing or wrong. The message says which one."""


@dataclass(frozen=True)
class Settings:
    openai_api_key: str | None = None
    openai_model: str = "gpt-4o-mini"
    openai_base_url: str | None = None
    # Use the offline demo model instead of OpenAI.
    demo: bool = False

    database: Path = PROJECT_ROOT / "data" / "triages.sqlite"
    frontend_dist: Path = PROJECT_ROOT / "frontend" / "dist"
    teams: tuple[Team, ...] = DEFAULT_TEAMS

    # Tickets stay in the database unless GitHub is asked for by name.
    tickets: TrackerName = "practice"
    github_token: str | None = field(default=None, repr=False)
    github_repo: str | None = None

    # There is no login, so only this computer can connect by default.
    host: str = "127.0.0.1"
    port: int = 8000

    max_report_chars: int = 20_000
    # Room for a full report in which every character is escaped in JSON.
    max_body_bytes: int = 256 * 1024
    max_running: int = 2
    max_waiting: int = 10

    model_timeout_seconds: float = 60
    # Extra HTTP attempts by the OpenAI SDK when a call fails to go through.
    model_http_retries: int = 2


def load_settings(env: Mapping[str, str] | None = None) -> Settings:
    """Read settings from the environment, and from .env if `env` is not given."""
    if env is None:
        # The exact path, because a search would also look in parent folders.
        load_dotenv(PROJECT_ROOT / ".env")
        env = os.environ

    defaults = Settings()
    teams_file = env.get("TEAMS_FILE")
    return Settings(
        openai_api_key=env.get("OPENAI_API_KEY") or None,
        openai_model=env.get("OPENAI_MODEL") or defaults.openai_model,
        openai_base_url=env.get("OPENAI_BASE_URL") or None,
        demo=env.get("TRIAGE_DEMO") == "1",
        database=Path(env.get("TRIAGE_DB") or defaults.database),
        frontend_dist=Path(env.get("FRONTEND_DIST") or defaults.frontend_dist),
        teams=_read_teams(Path(teams_file)) if teams_file else defaults.teams,
        **_read_tickets(env),
        host=env.get("HOST") or defaults.host,
        port=int(env.get("PORT") or defaults.port),
    )


def _read_tickets(env: Mapping[str, str]) -> dict[str, str | None]:
    tickets = (env.get("TICKETS") or "practice").strip()
    if tickets == "practice":
        return {"tickets": tickets}
    if tickets != "github":
        raise SettingsError("TICKETS has to be practice or github.")

    token = (env.get("GITHUB_TOKEN") or "").strip()
    repo = (env.get("GITHUB_REPO") or "").strip()
    if not token:
        raise SettingsError("TICKETS=github also needs GITHUB_TOKEN.")
    if not _REPO.fullmatch(repo):
        raise SettingsError("TICKETS=github also needs GITHUB_REPO, written as owner/name.")
    return {"tickets": tickets, "github_token": token, "github_repo": repo}


def _read_teams(path: Path) -> tuple[Team, ...]:
    return tuple(Team(**item) for item in json.loads(path.read_text("utf-8")))
