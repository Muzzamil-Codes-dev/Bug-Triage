import json
import time

import pytest

from bug_triage.triage.redaction import hide_secrets

# Put together here, so that secret scanners do not flag this file.
GITHUB_TOKEN = "gh" + "p_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8"
OPENAI_KEY = "s" + "k-proj-" + "abcDEF123456ghiJKL789"
AWS_KEY = "AK" + "IA" + "ABCDEFGHIJKLMNOP"
JWT = "ey" + "JhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.c2lnbmF0dXJl"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (f"push with {GITHUB_TOKEN} failed", "push with [HIDDEN] failed"),
        (f"key {OPENAI_KEY}.", "key [HIDDEN]."),
        (f"id {AWS_KEY}", "id [HIDDEN]"),
        (f"cookie jar has {JWT}", "cookie jar has [HIDDEN]"),
        ("postgres://app:hunter2@db:5432/x", "postgres://app:[HIDDEN]@db:5432/x"),
        ("postgres://app:p@ss@db/x", "postgres://app:[HIDDEN]@db/x"),
        ("Authorization: Bearer abc.def", "Authorization: Bearer [HIDDEN]"),
        ("curl -H 'authorization: Basic YWJj'", "curl -H 'authorization: Basic [HIDDEN]'"),
        ("sent bearer abcdef0123456789", "sent bearer [HIDDEN]"),
        ("Cookie: sid=1; csrf=2\nHost: x", "Cookie: [HIDDEN]\nHost: x"),
        ("password=hunter2 rest", "password=[HIDDEN] rest"),
        ('{"api_key": "abc 123", "a": 1}', '{"api_key": [HIDDEN], "a": 1}'),
        ("AWS_SECRET_ACCESS_KEY=abc/def", "AWS_SECRET_ACCESS_KEY=[HIDDEN]"),
        ("/reset?token=abc123&user=1", "/reset?token=[HIDDEN]&user=1"),
        (
            "-----BEGIN RSA PRIVATE KEY-----\nMIIE\n-----END RSA PRIVATE KEY-----\nok",
            "[HIDDEN]\nok",
        ),
        ("-----BEGIN PRIVATE KEY-----\ncut off", "[HIDDEN]"),
    ],
)
def test_hides_likely_secrets(text, expected):
    assert hide_secrets(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "Password reset tokens were moved from Redis to Postgres.",
        "password = null and token: None",
        "max_tokens: 4096",
        "session.user_id = user.id at https://example.com:8080/a@b",
        "The risk-assessment-page-is-broken today",
    ],
)
def test_leaves_ordinary_text_alone(text):
    assert hide_secrets(text) == text


def test_hiding_twice_changes_nothing():
    once = hide_secrets("password=hunter2, Authorization: Bearer abcdef012345678")

    assert hide_secrets(once) == once


@pytest.mark.parametrize(
    "piece", ["a", "eyJ", "password ", "password=", "://a:", "sk-", "bearer ", "\n"]
)
def test_long_reports_are_scanned_quickly(piece):
    report = json.dumps(piece * 20_000)[:20_000]
    started = time.monotonic()

    hide_secrets(report)

    assert time.monotonic() - started < 1
