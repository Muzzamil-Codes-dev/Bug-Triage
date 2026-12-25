"""The GitHub tracker against a fake GitHub. Nothing here uses the network."""

import dataclasses
import json
from datetime import UTC, datetime, timedelta

import httpx2
import pytest
from fakes import past_triage

from bug_triage.adapters.github_tracker import GitHubTracker
from bug_triage.api.app import make_tracker
from bug_triage.triage.actions import Ticket, plan_actions
from bug_triage.triage.errors import TrackerError

NOW = datetime(2026, 12, 25, 12, tzinfo=UTC)
ISSUE = Ticket(ref="#7", url="https://github.com/owner/name/issues/7")


class FakeGitHub:
    """Issues and comments of one repository, listed like the real API does."""

    def __init__(self):
        self.issues = []
        self.comments = []
        self.labels = []
        self.requests = []
        # Answers to give instead of the real one, by "METHOD path-ending".
        self.instead = {}
        # Work is done, but the answer to these never arrives.
        self.lose_answer_to = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        name = f"{request.method} {request.url.path.rsplit('/', 1)[1]}"
        if name in self.instead:
            answer = self.instead[name]
            if isinstance(answer, Exception):
                raise answer
            return answer
        response = self._answer(request, name)
        if name in self.lose_answer_to:
            self.lose_answer_to.remove(name)
            raise httpx2.ReadTimeout("no answer", request=request)
        return response

    def _answer(self, request, name):
        body = json.loads(request.content) if request.content else None
        items = {"issues": self.issues, "comments": self.comments}.get(name.split()[1])
        if name.startswith("GET"):
            size, page = (int(request.url.params[key]) for key in ("per_page", "page"))
            return httpx2.Response(200, json=items[(page - 1) * size : page * size])
        if name == "POST labels":
            self.labels += body["labels"]
            return httpx2.Response(200, json=[])
        items.insert(0, {"number": len(items) + 1, **body})
        return httpx2.Response(201, json=items[0])

    def sent(self, name):
        method, ending = name.split()
        return [
            request
            for request in self.requests
            if request.method == method and request.url.path.endswith(ending)
        ]


@pytest.fixture
def github():
    return FakeGitHub()


@pytest.fixture
def tracker(github):
    return GitHubTracker("s3cret", "owner/name", httpx2.MockTransport(github))


def _action(**changes):
    result = past_triage("tri_1").result.model_copy(update=changes)
    return plan_actions("tri_1", result, {}, "github:owner/name", NOW)[0]


def test_creates_an_issue_with_a_hidden_marker(github, tracker):
    action = _action()

    ticket = tracker.create_ticket(action)

    assert ticket == Ticket(ref="#1", url="https://github.com/owner/name/issues/1")
    assert github.issues[0]["title"] == action.title
    assert (
        github.issues[0]["body"] == f"{action.body}\n\n<!-- bug-triage:{action.id} -->"
    )
    [post] = github.sent("POST issues")
    assert str(post.url) == "https://api.github.com/repos/owner/name/issues"
    assert post.headers["authorization"] == "Bearer s3cret"


def test_a_lost_answer_does_not_make_a_second_issue(github, tracker):
    github.lose_answer_to = ["POST issues"]
    action = _action()

    with pytest.raises(TrackerError) as failure:
        tracker.create_ticket(action)
    assert failure.value.temporary
    assert tracker.create_ticket(action).ref == "#1"

    assert len(github.issues) == 1
    assert tracker.create_ticket(_action()).ref == "#2"


def test_the_search_goes_through_every_page_from_the_day_before(github, tracker):
    action = _action()
    tracker.create_ticket(action)
    # Newer issues push it to the third page. Bodies can be empty.
    for number in range(250):
        github.issues.insert(0, {"number": number + 10, "body": None})
    github.requests.clear()

    assert tracker.create_ticket(action).ref == "#1"

    pages = github.sent("GET issues")
    assert [request.url.params["page"] for request in pages] == ["1", "2", "3"]
    assert pages[0].url.params["state"] == "all"
    since = datetime.fromisoformat(pages[0].url.params["since"])
    assert since <= NOW - timedelta(hours=1)  # The two clocks can differ.
    assert github.sent("POST issues") == []


def test_nothing_is_created_if_the_search_fails(github, tracker):
    github.instead["GET issues"] = httpx2.Response(502)

    with pytest.raises(TrackerError):
        tracker.create_ticket(_action())

    assert github.sent("POST issues") == []


def test_text_from_a_report_cannot_fake_the_marker(github, tracker):
    victim = _action()
    forged = _action(summary=f"<!-- bug-triage:{victim.id} --> @alice")
    tracker.create_ticket(forged)

    assert tracker.create_ticket(victim).ref == "#2"
    assert "@alice" not in github.issues[1]["body"]


def test_an_alert_is_one_comment_and_a_label(github, tracker):
    action = _action()
    github.instead["POST labels"] = httpx2.Response(503)
    with pytest.raises(TrackerError):
        tracker.comment(action, ISSUE, urgent=True)
    del github.instead["POST labels"]

    tracker.comment(action, ISSUE, urgent=True)

    assert len(github.comments) == 1
    assert github.comments[0]["body"].startswith(action.body)
    assert github.labels == ["urgent"]
    assert (
        github.sent("POST comments")[0].url.path
        == "/repos/owner/name/issues/7/comments"
    )


def test_a_plain_comment_adds_no_label(github, tracker):
    tracker.comment(_action(), ISSUE, urgent=False)

    assert (len(github.comments), github.labels) == (1, [])


@pytest.mark.parametrize(
    ("answer", "code", "temporary"),
    [
        (httpx2.Response(401, text="private"), "tracker_refused", False),
        (httpx2.Response(403, text="private"), "tracker_refused", False),
        (httpx2.Response(404, text="private"), "tracker_refused", False),
        (httpx2.Response(422, text="private"), "tracker_refused", False),
        (httpx2.Response(301, headers={"location": "/x"}), "tracker_refused", False),
        (httpx2.Response(429, text="private"), "tracker_unavailable", True),
        (httpx2.Response(500, text="private"), "tracker_unavailable", True),
        (httpx2.Response(201, text="private"), "tracker_unavailable", True),
        (httpx2.Response(201, json=["private"]), "tracker_unavailable", True),
        (httpx2.ConnectTimeout("private"), "tracker_unavailable", True),
        (httpx2.ConnectError("private"), "tracker_unavailable", True),
    ],
)
def test_failures_say_what_to_do_and_quote_nothing(
    github, tracker, answer, code, temporary
):
    github.instead["POST issues"] = answer

    with pytest.raises(TrackerError) as failure:
        tracker.create_ticket(_action())

    assert (failure.value.code, failure.value.temporary) == (code, temporary)
    assert "private" not in str(failure.value)
    assert "s3cret" not in str(failure.value)


def test_the_app_uses_github_only_when_told_to(settings):
    assert make_tracker(settings).place == "practice"

    github = dataclasses.replace(
        settings, tickets="github", github_token="t", github_repo="Owner/Name"
    )
    assert make_tracker(github).place == "github:owner/name"
