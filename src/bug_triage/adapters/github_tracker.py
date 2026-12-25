"""Tickets as GitHub issues, through the REST API."""

from collections.abc import Iterator
from datetime import timedelta
from typing import Any

import httpx2

from bug_triage.triage.actions import Action, Ticket
from bug_triage.triage.errors import TrackerError

API_URL = "https://api.github.com"
URGENT_LABEL = "urgent"
TIMEOUT_SECONDS = 10
PAGE_SIZE = 100

# GitHub's clock and this one can differ, so look a little further back.
CLOCK_MARGIN = timedelta(days=1)


class GitHubTracker:
    name = "github"

    def __init__(
        self, token: str, repo: str, transport: httpx2.BaseTransport | None = None
    ):
        """`repo` is owner/name. Tests pass their own `transport`."""
        self.place = f"github:{repo.lower()}"
        self._repo = repo
        self._client = httpx2.Client(
            base_url=f"{API_URL}/repos/{repo}",
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
                "User-Agent": "bug-triage",
            },
            timeout=TIMEOUT_SECONDS,
            transport=transport,
        )

    def open(self) -> None:
        """Nothing to prepare. The token is first tried when an action runs."""

    def create_ticket(self, action: Action) -> Ticket:
        number = self._find("/issues", action, state="all")
        if number is None:
            created = self._send(
                "POST",
                "/issues",
                json={"title": action.title, "body": _with_marker(action)},
            )
            number = _number(created)
        # Built here, because the UI makes a link of it.
        url = f"https://github.com/{self._repo}/issues/{number}"
        return Ticket(ref=f"#{number}", url=url)

    def comment(self, action: Action, ticket: Ticket, urgent: bool) -> None:
        issue = f"/issues/{int(ticket.ref.removeprefix('#'))}"
        if self._find(f"{issue}/comments", action) is None:
            self._send("POST", f"{issue}/comments", json={"body": _with_marker(action)})
        if urgent:
            # Adding a label that is already there changes nothing.
            self._send("POST", f"{issue}/labels", json={"labels": [URGENT_LABEL]})

    def _find(self, path: str, action: Action, **params: str) -> int | None:
        """The number of the issue, or the id of the comment, made for this action.

        This reads the lists and not GitHub's search, which can take a while to
        know about something new.
        """
        marker = _marker(action)
        since = (action.created_at - CLOCK_MARGIN).strftime("%Y-%m-%dT%H:%M:%SZ")
        found = [
            _number(item)
            for item in self._list(path, since=since, **params)
            if marker in (item.get("body") or "")
        ]
        # If somebody copied the text into another issue, the first is the real one.
        return min(found, default=None)

    def _list(self, path: str, **params: str) -> Iterator[dict[str, Any]]:
        page = 1
        while True:
            query = {**params, "per_page": str(PAGE_SIZE), "page": str(page)}
            items = self._send("GET", path, params=query)
            if not isinstance(items, list) or not all(
                isinstance(i, dict) for i in items
            ):
                raise _odd_answer()
            yield from items
            if len(items) < PAGE_SIZE:
                return
            page += 1

    def _send(self, method: str, path: str, **options: Any) -> Any:
        # The answer is never quoted in an error, because nobody has vetted it.
        try:
            response = self._client.request(method, path, **options)
        except httpx2.TransportError as error:  # includes timeouts
            raise _unavailable("GitHub could not be reached in time.") from error
        status = response.status_code
        if status == 429:
            raise _unavailable("GitHub is limiting requests.")
        if status >= 500:
            raise _unavailable("GitHub had a problem.")
        if not response.is_success:
            raise TrackerError("tracker_refused", _refusal(status), temporary=False)
        try:
            return response.json()
        except ValueError as error:
            raise _odd_answer() from error


def _marker(action: Action) -> str:
    """Hidden on the page. The id is random, so no report can contain it."""
    return f"<!-- bug-triage:{action.id} -->"


def _with_marker(action: Action) -> str:
    return f"{action.body}\n\n{_marker(action)}"


def _number(item: Any) -> int:
    """Issues have a number, and comments only an id."""
    number = item.get("number", item.get("id")) if isinstance(item, dict) else None
    if not isinstance(number, int):
        raise _odd_answer()
    return number


def _refusal(status: int) -> str:
    if status == 401:
        return "GitHub refused the token. Check GITHUB_TOKEN."
    if status == 403:
        return (
            "GitHub does not allow this. Check that the token may write issues, or wait "
            "if the app sent many requests."
        )
    if status in (301, 307, 308, 404, 410):
        return (
            "GitHub does not find the repository or the ticket. Check GITHUB_REPO, what "
            "the token may see, and that issues are turned on."
        )
    return f"GitHub refused the request with status {status}."


def _unavailable(what: str) -> TrackerError:
    return TrackerError(
        "tracker_unavailable", f"{what} Try again in a moment.", temporary=True
    )


def _odd_answer() -> TrackerError:
    # Temporary, because the next attempt looks up what was really done.
    return _unavailable("GitHub gave an answer that the app does not understand.")
