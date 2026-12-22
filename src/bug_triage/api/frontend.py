"""Serve the built React app next to the API."""

from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse, Response
from starlette.exceptions import HTTPException
from starlette.types import Receive, Scope, Send

NOT_BUILT_PAGE = """<!doctype html>
<html lang="en">
<head><meta charset="utf-8"><title>Bug Triage</title></head>
<body style="font-family: system-ui, sans-serif; max-width: 40rem; margin: 4rem auto; padding: 0 1rem;">
  <h1>The frontend has not been built yet</h1>
  <p>Start the app with <code>uv run bug-triage-project</code>, which builds it,
  or build it yourself:</p>
  <pre>npm install --prefix frontend
npm run build --prefix frontend</pre>
  <p>The API is running: see <a href="/docs">/docs</a>.</p>
</body>
</html>"""


def add_frontend(app: FastAPI, dist: Path) -> None:
    """Answer every address that no route matched.

    This is the router's fallback and not a catch-all route, because such a
    route would also swallow wrong methods on real API addresses.
    """

    not_found = app.router.default

    async def fallback(scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await not_found(scope, receive, send)
            return

        request = Request(scope)
        path = request.url.path
        is_api = path == "/api" or path.startswith("/api/")
        if is_api or request.method not in ("GET", "HEAD"):
            raise HTTPException(404)
        await _page(dist, path)(scope, receive, send)

    app.router.default = fallback


def _page(dist: Path, path: str) -> Response:
    root = dist.resolve()
    if not (root / "index.html").is_file():
        return HTMLResponse(NOT_BUILT_PAGE)
    try:
        file = (root / path.lstrip("/")).resolve()
        # Checked after resolving, so "../" cannot reach other files.
        if file.is_relative_to(root) and file.is_file():
            return FileResponse(file)
    except (OSError, ValueError):  # names that no file can have
        pass
    # The React app reads the address itself and shows the right page.
    return FileResponse(root / "index.html", headers={"Cache-Control": "no-cache"})
