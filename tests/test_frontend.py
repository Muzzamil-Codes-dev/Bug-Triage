import os

import pytest
from fakes import ScriptedModel

from bug_triage.frontend_build import needs_build


@pytest.fixture
def client(start_api, settings):
    dist = settings.frontend_dist
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<h1>The UI</h1>")
    (dist / "assets" / "app.js").write_text("run()")
    (dist.parent / "private.txt").write_text("private")
    return start_api(ScriptedModel()).client


@pytest.mark.parametrize("path", ["/", "/triages/tri_1", "/no/such/page", "/apis", "/%00"])
def test_pages_get_the_react_app(client, path):
    response = client.get(path)

    assert response.status_code == 200
    assert "The UI" in response.text
    assert response.headers["content-type"].startswith("text/html")


def test_built_files_are_served(client):
    response = client.get("/assets/app.js")

    assert response.text == "run()"
    assert "javascript" in response.headers["content-type"]


@pytest.mark.parametrize(
    "path", ["/..%2fprivate.txt", "/%2e%2e/private.txt", "/assets/..%2f..%2fprivate.txt"]
)
def test_files_outside_the_build_are_never_served(client, path):
    assert "private" not in client.get(path).text


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/api"),
        ("GET", "/api/nope"),
        ("GET", "/api/v1/nope"),
        ("GET", "/api/v1/triages/"),
        ("POST", "/api/v1/nope"),
        ("POST", "/nope"),
    ],
)
def test_unknown_api_paths_are_json_problems(client, method, path):
    response = client.request(method, path)

    assert response.status_code == 404
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json()["type"] == "/problems/not-found"


def test_docs_and_health_are_not_hidden(client):
    assert "swagger" in client.get("/docs").text.lower()
    assert client.get("/healthz").json() == {"status": "ok"}


def test_build_instructions_when_there_is_no_build(start_api):
    response = start_api(ScriptedModel()).client.get("/")

    assert response.status_code == 200
    assert "npm run build" in response.text


def _make_frontend(tmp_path, built):
    (tmp_path / "src").mkdir()
    source = tmp_path / "src" / "App.jsx"
    source.write_text("export default 1")
    os.utime(source, (1_000, 1_000))
    if built:
        (tmp_path / "dist").mkdir()
        index = tmp_path / "dist" / "index.html"
        index.write_text("<html></html>")
        os.utime(index, (2_000, 2_000))
    return source


def test_needs_build_when_never_built(tmp_path):
    _make_frontend(tmp_path, built=False)

    assert needs_build(tmp_path) is True


def test_needs_build_only_after_a_change(tmp_path):
    source = _make_frontend(tmp_path, built=True)
    assert needs_build(tmp_path) is False

    os.utime(source, (3_000, 3_000))
    assert needs_build(tmp_path) is True
