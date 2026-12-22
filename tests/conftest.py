import time

import pytest
from fastapi.testclient import TestClient

from bug_triage.api.app import create_app
from bug_triage.settings import Settings


class Api:
    """The real app with a scripted model and a database of its own."""

    def __init__(self, client: TestClient):
        self.client = client

    def submit(self, report: str, **headers):
        return self.client.post(
            "/api/v1/triages", json={"report": report}, headers=headers
        )

    def get(self, triage_id: str) -> dict:
        return self.client.get(f"/api/v1/triages/{triage_id}").json()

    def review(self, triage: dict, decision: str, **body):
        return self.client.post(
            f"/api/v1/triages/{triage['id']}/reviews",
            json={"decision": decision, "version": triage["version"], **body},
        )

    def retry(self, triage: dict):
        return self.client.post(f"/api/v1/triages/{triage['id']}/retry")

    def finished(self, triage: dict) -> dict:
        """Poll as a real client would, until the run is over."""
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            current = self.get(triage["id"])
            if current["status"] not in ("queued", "running"):
                return current
            time.sleep(0.01)
        raise AssertionError(f"still {current['status']}")


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(
        database=tmp_path / "data" / "triages.sqlite",
        frontend_dist=tmp_path / "dist",
    )


@pytest.fixture
def start_api(settings):
    """Start the app with a model. Starting twice is like a restart."""
    clients = []

    def start(model, app_settings=settings) -> Api:
        client = TestClient(create_app(app_settings, model), raise_server_exceptions=False)
        client.__enter__()
        clients.append(client)
        return Api(client)

    yield start
    for client in clients:
        client.__exit__(None, None, None)
