import json
import subprocess
import sys

import pytest

from bug_triage import cli
from bug_triage.settings import Settings, SettingsError, load_settings


def test_defaults():
    settings = load_settings({})

    assert settings == Settings()
    assert settings.openai_model == "gpt-4o-mini"
    assert settings.host == "127.0.0.1"
    assert settings.demo is False


def test_reads_the_environment(tmp_path):
    teams = tmp_path / "teams.json"
    teams.write_text(json.dumps([{"id": "a", "name": "A", "description": "All"}]))

    settings = load_settings(
        {
            "OPENAI_API_KEY": "k",
            "OPENAI_MODEL": "m",
            "OPENAI_BASE_URL": "http://127.0.0.1:1/v1",
            "TRIAGE_DEMO": "1",
            "TRIAGE_DB": str(tmp_path / "x.sqlite"),
            "TEAMS_FILE": str(teams),
            "PORT": "8180",
        }
    )

    assert settings.openai_model == "m"
    assert settings.openai_base_url == "http://127.0.0.1:1/v1"
    assert settings.demo is True
    assert settings.port == 8180
    assert [team.id for team in settings.teams] == ["a"]


@pytest.mark.parametrize("value", ["0", "true", ""])
def test_demo_is_on_only_for_1(value):
    assert load_settings({"TRIAGE_DEMO": value}).demo is False


def test_github_needs_a_token_and_a_repository():
    env = {"TICKETS": "github", "GITHUB_TOKEN": "t0ken", "GITHUB_REPO": "owner/name"}

    settings = load_settings(env)
    assert (settings.tickets, settings.github_repo) == ("github", "owner/name")
    assert "t0ken" not in repr(settings)

    for name in ("GITHUB_TOKEN", "GITHUB_REPO"):
        with pytest.raises(SettingsError, match=name):
            load_settings({**env, name: " "})
    for repo in ("name", "owner/name/more", "https://github.com/owner/name", "o/..", "o/a b"):
        with pytest.raises(SettingsError, match="GITHUB_REPO"):
            load_settings({**env, "GITHUB_REPO": repo})


def test_tickets_stay_on_this_computer_unless_asked():
    # A token alone, which many people have set for other tools, changes nothing.
    env = {"GITHUB_TOKEN": "t", "GITHUB_REPO": "owner/name"}

    assert load_settings(env).tickets == "practice"
    assert load_settings({**env, "TICKETS": "practice"}).tickets == "practice"
    with pytest.raises(SettingsError, match="TICKETS"):
        load_settings({**env, "TICKETS": "jira"})


def test_the_command_explains_a_missing_setting_without_a_traceback(monkeypatch):
    def refuse():
        raise SettingsError("Set GITHUB_TOKEN.")

    monkeypatch.setattr(cli, "load_settings", refuse)
    monkeypatch.setattr(sys, "argv", ["bug-triage-project"])
    with pytest.raises(SystemExit, match="GITHUB_TOKEN"):
        cli.main()


def test_importing_and_building_the_app_opens_nothing(tmp_path):
    """In a fresh process: no files, sockets or databases before the start."""
    code = f"""
import sys
from pathlib import Path
import bug_triage.cli
from bug_triage.api.app import create_app
from bug_triage.settings import Settings

def refuse(event, args):
    if event in ("sqlite3.connect", "socket.connect"):
        raise SystemExit(event)

sys.addaudithook(refuse)
create_app(Settings(database=Path({str(tmp_path / "x" / "db")!r})))
"""
    subprocess.run([sys.executable, "-c", code], check=True, timeout=60)
    assert list(tmp_path.iterdir()) == []
