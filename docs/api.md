# The API

Everything is JSON and lives under `/api/v1`. A running server also has
interactive docs at `/docs` and the OpenAPI file at `/openapi.json`.

There is no login. The server listens on `127.0.0.1` by default, so only
programs on the same computer can reach it. If you set `HOST` to something else,
put a proxy that checks who is connecting in front of it.

The answers below come from the demo mode. You can repeat them without a key:

```
TRIAGE_DEMO=1 uv run bug-triage-project --no-browser
```

A test sends every `curl` command on this page and compares the answers.

## Submit a report

```bash
curl -X POST http://127.0.0.1:8000/api/v1/triages \
  -H 'Content-Type: application/json' \
  -H 'Idempotency-Key: 7f3c' \
  -d '{"report": "Checkout fails with HTTP 500 for many customers.\nService: shop-api\nRecent changes: v2.14 moved the timeout setting."}'
```

Status `202`. The run happens in the background, and the `Location` header holds
the address to poll.

```json
{
  "id": "tri_9f2c4e1ab03d",
  "status": "queued",
  "version": 1,
  "report": "Checkout fails with HTTP 500 for many customers.\nService: shop-api\nRecent changes: v2.14 moved the timeout setting.",
  "created_at": "2026-12-22T12:19:51Z",
  "updated_at": "2026-12-22T12:19:51Z",
  "steps": [
    {"name": "extract", "status": "pending"},
    {"name": "duplicates", "status": "pending"},
    {"name": "assess", "status": "pending"},
    {"name": "check", "status": "pending"}
  ],
  "result": null,
  "error": null,
  "reviews": []
}
```

`Idempotency-Key` is optional. Sending the same key and report again returns the
same triage, so a client can safely repeat a request that got no answer.

## Get a triage

Poll this about once a second while the status is `queued` or `running`.

```bash
curl http://127.0.0.1:8000/api/v1/triages/tri_9f2c4e1ab03d
```

Status `200`.

```json
{
  "id": "tri_9f2c4e1ab03d",
  "status": "awaiting_review",
  "version": 3,
  "report": "Checkout fails with HTTP 500 for many customers.\nService: shop-api\nRecent changes: v2.14 moved the timeout setting.",
  "created_at": "2026-12-22T12:19:51Z",
  "updated_at": "2026-12-22T12:19:52Z",
  "steps": [
    {"name": "extract", "status": "done"},
    {"name": "duplicates", "status": "done"},
    {"name": "assess", "status": "done"},
    {"name": "check", "status": "done"}
  ],
  "result": {
    "title": "Checkout fails with HTTP 500 for many customers.",
    "summary": "Checkout fails with HTTP 500 for many customers.",
    "severity": {"value": "high", "reason": "A core function is broken for some users."},
    "team": {"id": "payments", "name": "Payments"},
    "components": [
      "shop-api"
    ],
    "causes": [
      {
        "text": "A recent change may be the cause: v2.14 moved the timeout setting.",
        "evidence_ids": [
          "e1"
        ]
      }
    ],
    "actions": [
      "Reproduce the problem with the steps in the report.",
      "Compare the behaviour before and after the most recent change.",
      "Add a test that fails in the same way before fixing it."
    ],
    "evidence": [
      {"id": "e1", "quote": "Recent changes: v2.14 moved the timeout setting.", "start": 67, "end": 115, "supports": "cause"},
      {"id": "e2", "quote": "Checkout fails with HTTP 500 for many customers.", "start": 0, "end": 48, "supports": "impact"},
      {"id": "e3", "quote": "Service: shop-api", "start": 49, "end": 66, "supports": "component"}
    ],
    "dropped_evidence": 0,
    "duplicates": [],
    "open_questions": [
      "This is a demo answer made with simple word rules, not by a model."
    ],
    "corrected_fields": []
  },
  "error": null,
  "reviews": []
}
```

- `start` and `end` count Unicode code points in `report`, and `end` is
  exclusive. In JavaScript that is `Array.from(report).slice(start, end).join("")`.
- `dropped_evidence` is the number of quotes that were not in the report.
- `error` is only set when the status is `failed`.

## List triages

Newest first. `status`, `limit` (1 to 100, normally 20) and `cursor` are
optional. Pass `next_cursor` as `cursor` to get the next page.

```bash
curl 'http://127.0.0.1:8000/api/v1/triages?status=awaiting_review&limit=20'
```

Status `200`.

```json
{
  "items": [
    {
      "id": "tri_9f2c4e1ab03d",
      "status": "awaiting_review",
      "version": 3,
      "title": "Checkout fails with HTTP 500 for many customers.",
      "severity": "high",
      "team": {"id": "payments", "name": "Payments"},
      "created_at": "2026-12-22T12:19:51Z",
      "updated_at": "2026-12-22T12:19:52Z"
    }
  ],
  "next_cursor": null
}
```

## Review a triage

`decision` is `approve`, `reject` or `revise`. `version` is the version you
looked at. `revise` needs `feedback` and starts a new run. `corrections` only go
with `approve`, and can hold `severity`, `team` and `components`.

```bash
curl -X POST http://127.0.0.1:8000/api/v1/triages/tri_9f2c4e1ab03d/reviews \
  -H 'Content-Type: application/json' \
  -d '{"decision": "approve", "version": 3, "corrections": {"severity": "critical"}}'
```

Status `201`. The answer is the whole triage, with these parts changed:

```json
{
  "status": "approved",
  "version": 4,
  "reviews": [
    {
      "decision": "approve",
      "feedback": null,
      "corrections": {"severity": "critical", "team": null, "components": null},
      "version": 3,
      "created_at": "2026-12-22T12:19:52Z"
    }
  ]
}
```

Sending the same review again fails, because the triage has moved on:

```bash
curl -X POST http://127.0.0.1:8000/api/v1/triages/tri_9f2c4e1ab03d/reviews \
  -H 'Content-Type: application/json' \
  -d '{"decision": "approve", "version": 3}'
```

Status `409`.

```json
{
  "type": "/problems/stale-version",
  "title": "This triage changed",
  "status": 409,
  "detail": "You reviewed version 3, but this triage is now at version 4. Load it again and check what changed."
}
```

## Retry a failed run

`POST /api/v1/triages/{id}/retry` has no body and answers `202` with the triage.
It only works when the status is `failed`:

```bash
curl -X POST http://127.0.0.1:8000/api/v1/triages/tri_9f2c4e1ab03d/retry
```

Status `409`.

```json
{
  "type": "/problems/not-retryable",
  "title": "This triage cannot be retried",
  "status": 409,
  "detail": "This triage is approved. Only a failed one can be retried."
}
```

## Options

The choices and limits that a client needs. `demo` is true when the offline demo
model is on.

```bash
curl http://127.0.0.1:8000/api/v1/options
```

Status `200`.

```json
{
  "severities": [
    {"value": "critical", "description": "Data is lost or exposed, or a core function is broken for everyone."},
    {"value": "high", "description": "A core function is broken for some users, or another function is broken for many with no workaround."},
    {"value": "medium", "description": "Something is broken with limited reach, or the impact is not clear."},
    {"value": "low", "description": "Cosmetic, or a small inconvenience."}
  ],
  "teams": [
    {"id": "payments", "name": "Payments", "description": "Checkout, orders, refunds and payment providers."},
    {"id": "accounts", "name": "Accounts", "description": "Sign-up, login, passwords, sessions and permissions."},
    {"id": "web", "name": "Web", "description": "Pages, layout and anything that goes wrong in the browser."},
    {"id": "platform", "name": "Platform", "description": "Servers, databases, queues, deployments and networking."},
    {"id": "triage", "name": "Triage desk", "description": "Takes reports that no other team clearly owns."}
  ],
  "max_report_chars": 20000,
  "demo": true
}
```

## Errors

Every error is `application/problem+json`. Validation errors also list the
fields:

```bash
curl -X POST http://127.0.0.1:8000/api/v1/triages \
  -H 'Content-Type: application/json' \
  -d '{"report": ""}'
```

Status `422`.

```json
{
  "type": "/problems/validation",
  "title": "The request is not valid",
  "status": 422,
  "detail": "report: Paste a bug report first.",
  "errors": [
    {"field": "report", "message": "Paste a bug report first."}
  ]
}
```

| `type` | Status | When |
|---|---|---|
| `/problems/not-found` | 404 | There is no such triage or address |
| `/problems/method-not-allowed` | 405 | The address exists, but not for this method |
| `/problems/stale-version` | 409 | Somebody changed the triage after you loaded it |
| `/problems/not-reviewable` | 409 | The triage is not awaiting review |
| `/problems/not-retryable` | 409 | The triage has not failed |
| `/problems/too-large` | 413 | The body is over 256 KiB |
| `/problems/validation` | 422 | A field is missing or wrong |
| `/problems/idempotency-key-reused` | 422 | The key belongs to a different report |
| `/problems/internal` | 500 | Unexpected. The server log has the details |
| `/problems/too-busy` | 503 | 10 runs are already waiting. `Retry-After` says when to try again |

A run that fails is not an HTTP error. The triage gets the status `failed` and
an `error` with one of these codes:

| `code` | Meaning |
|---|---|
| `model_unavailable` | No API key, a refused key, no credit, or no connection |
| `model_bad_answer` | The answer was cut off, refused or in the wrong shape |
| `call_limit` | The run reached its limit of 4 model calls |
| `interrupted` | The server stopped during the run |
| `internal` | Unexpected. The server log has the details |

## States

```
queued -> running -> awaiting_review -> approved
                                     -> rejected
                                     -> queued      (revise)
          running -> failed          -> queued      (retry)
```

`version` starts at 1 and goes up by 1 with every change of status. Runs live in
the server process. If it stops, unfinished runs become `failed` at the next
start and can be retried. Run only one server process per database.

## What happens in a run

1. **extract**: one model call reads the report and picks exact quotes. Code
   looks up every quote. If one is not in the report, the model gets one more
   try.
2. **duplicates**: finds nothing yet, because there is no search.
3. **assess**: one model call suggests the team, components, causes and next
   steps. It only sees quotes that passed the lookup.
4. **check**: code removes causes without evidence, keeps the team to the
   configured list, and applies the severity table in
   `src/bug_triage/triage/policy.py`.

That makes 2 model calls, or 3 when a quote had to be tried again. Code stops a
run that asks for more than 4. When a call does not get through, the OpenAI SDK
repeats the HTTP request at most 2 times, so the number of requests can be
higher than the number of calls.

## Secrets in reports

Before a report or feedback is saved or sent, likely secrets are replaced with
`[HIDDEN]`: known key and token formats, private keys, passwords in URLs,
authorization and cookie headers, and values after labels such as `password=`.

This is a safety net with holes. It misses secrets without a known format or
label, and it does not look for names or other personal data. Take secrets out
before you paste a report.
