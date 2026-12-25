"""The `bug-triage-project` command: build the UI if needed, start the server."""

import argparse
import logging
import subprocess
import threading
import webbrowser

import uvicorn

from bug_triage import frontend_build
from bug_triage.api.app import create_app
from bug_triage.settings import SettingsError, load_settings


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the Bug Triage web app.")
    parser.add_argument(
        "--no-browser",
        action="store_true",
        help="don't open the app in a web browser",
    )
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    try:
        settings = load_settings()
    except SettingsError as error:
        raise SystemExit(f"Cannot start: {error}") from None
    _ensure_frontend_built()

    if not args.no_browser:
        host = "127.0.0.1" if settings.host in ("0.0.0.0", "::") else settings.host
        url = f"http://{host}:{settings.port}"
        threading.Timer(1.5, webbrowser.open, args=[url]).start()

    uvicorn.run(create_app(settings), host=settings.host, port=settings.port)


def _ensure_frontend_built() -> None:
    if not frontend_build.needs_build():
        return

    print("Building the frontend...", flush=True)
    try:
        frontend_build.build()
    except (RuntimeError, subprocess.CalledProcessError) as error:
        print(f"Could not build the frontend: {error}", flush=True)
        print("The API will still run; see /docs.", flush=True)
