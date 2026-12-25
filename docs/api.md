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
  "created_at": "2026-12-22T12:21:43Z",
  "updated_at": "2026-12-22T12:21:43Z",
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
  "created_at": "2026-12-22T12:21:43Z",
  "updated_at": "2026-12-22T12:21:44Z",
  "steps": [
    {"name": "extract", "status": "done"},
    {"name": "duplicates", "status": "done"},
    {"name": "assess", "status": "done"},
    {"name": "check", "status": "done"}
  ],
  "result": {
    "title": "Checkout fails with HTTP 500 for many customers.",
    "summary": "Checkout fails with HTTP 500 for many customers.",
    "severity": {"value": "high", "reason": "A core flow is broken for some users."},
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
- `team` is null when the report does not show who owns the problem. An open
  question then asks for it.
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
      "created_at": "2026-12-22T12:21:43Z",
      "updated_at": "2026-12-22T12:21:44Z"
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
      "created_at": "2026-12-22T12:21:44Z"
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

## See what follows from an approval

An approval plans actions in a ticket system: a ticket for the problem, or a
comment if a duplicate already has a ticket, and an alert if it is urgent. This
list is empty until the triage is approved. Poll it while an action is `queued`
or `running`.

```bash
curl http://127.0.0.1:8000/api/v1/triages/tri_9f2c4e1ab03d/actions
```

Status `200`.

```json
{
  "items": [
    {
      "id": "act_5d0c7ae91b3f4e2a8c6d1f07",
      "triage_id": "tri_9f2c4e1ab03d",
      "version": 1,
      "kind": "create_ticket",
      "status": "waiting",
      "reason": "The severity is critical.",
      "title": "Checkout fails with HTTP 500 for many customers.",
      "body": "Checkout fails with HTTP 500 for many customers.\n\nSeverity: critical. The reviewer changed this from high.\nTeam: Payments\n\nLikely causes:\n\n- A recent change may be the cause: v2.14 moved the timeout setting.\n\nNext steps:\n\n- Reproduce the problem with the steps in the report.\n- Compare the behaviour before and after the most recent change.\n- Add a test that fails in the same way before fixing it.\n\nQuotes from the report:\n\n> Recent changes: v2.14 moved the timeout setting.\n\n> Checkout fails with HTTP 500 for many customers.\n\n> Service: shop-api",
      "ticket": null,
      "error": null,
      "attempts": 0,
      "events": [
        {
          "at": "2026-12-22T12:21:44Z",
          "what": "planned",
          "by": "rules",
          "note": null
        }
      ],
      "created_at": "2026-12-22T12:21:44Z",
      "updated_at": "2026-12-22T12:21:44Z"
    },
    {
      "id": "act_c81e2b7f4a9d4c0693ab5e18",
      "triage_id": "tri_9f2c4e1ab03d",
      "version": 1,
      "kind": "alert_team",
      "status": "waiting",
      "reason": "Alerts interrupt people, so a person always decides. The severity is critical.",
      "title": "Checkout fails with HTTP 500 for many customers.",
      "body": "This needs attention soon.\n\nSeverity: critical. The reviewer changed this from high.\nTeam: Payments\n\nCheckout fails with HTTP 500 for many customers.",
      "ticket": null,
      "error": null,
      "attempts": 0,
      "events": [
        {
          "at": "2026-12-22T12:21:44Z",
          "what": "planned",
          "by": "rules",
          "note": null
        }
      ],
      "created_at": "2026-12-22T12:21:44Z",
      "updated_at": "2026-12-22T12:21:44Z"
    }
  ],
  "tracker": "practice"
}
```

- `title` and `body` are exactly what will be sent. GitHub also gets an
  invisible marker, explained under "Never twice".
- `reason` says why the action waits, or why it did not have to.
- `ticket` is the ticket that a comment or an alert goes to, or the one that was
  created. It is null until there is one. `url` is null in the practice tracker.
- `error` is only set when the status is `failed`.
- `tracker` is `practice` or `github`.

## Decide about an action

`decision` is `approve` or `decline`. `version` is the version you looked at.

```bash
curl -X POST http://127.0.0.1:8000/api/v1/actions/act_c81e2b7f4a9d4c0693ab5e18/decisions \
  -H 'Content-Type: application/json' \
  -d '{"decision": "approve", "version": 1}'
```

An alert points to its ticket, so this one is too early. Status `409`.

```json
{
  "type": "/problems/ticket-not-ready",
  "title": "The ticket is not done yet",
  "status": 409,
  "detail": "The alert points to the ticket, so the ticket has to be done first."
}
```

The ticket itself can be approved:

```bash
curl -X POST http://127.0.0.1:8000/api/v1/actions/act_5d0c7ae91b3f4e2a8c6d1f07/decisions \
  -H 'Content-Type: application/json' \
  -d '{"decision": "approve", "version": 1}'
```

Status `201`. The answer is the whole action, with these parts changed:

```json
{
  "status": "queued",
  "version": 2,
  "events": [
    {"at": "2026-12-22T12:21:44Z", "what": "planned", "by": "rules", "note": null},
    {"at": "2026-12-22T12:21:50Z", "what": "approved", "by": "person", "note": null}
  ]
}
```

Declining the ticket also declines an alert that waits for it.

## Retry a failed action

`POST /api/v1/actions/{id}/retry` has no body and answers `202` with the action.
It only works when the status is `failed`:

```bash
curl -X POST http://127.0.0.1:8000/api/v1/actions/act_c81e2b7f4a9d4c0693ab5e18/retry
```

Status `409`.

```json
{
  "type": "/problems/not-retryable",
  "title": "This action cannot be retried",
  "status": 409,
  "detail": "This action is waiting. Only a failed one can be retried."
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
    {"value": "critical", "description": "A core flow or data is lost for most users, or a security breach."},
    {"value": "high", "description": "A core flow is broken for some users."},
    {"value": "medium", "description": "Something is broken, but there is a workaround or it is not a core flow."},
    {"value": "low", "description": "Cosmetic or minor."}
  ],
  "teams": [
    {"id": "payments", "name": "Payments", "description": "Checkout, charges, refunds and payment providers."},
    {"id": "identity", "name": "Identity", "description": "Sign-up, sign in, passwords, sessions and permissions."},
    {"id": "storefront", "name": "Storefront", "description": "The website: pages, layout, cart and browser problems."},
    {"id": "mobile", "name": "Mobile", "description": "The iOS and Android apps."},
    {"id": "orders", "name": "Orders", "description": "Placed orders, order history, shipping and returns."},
    {"id": "search", "name": "Search", "description": "Search results, filters, ranking and the search index."},
    {"id": "notifications", "name": "Notifications", "description": "Emails, text messages and push messages."},
    {"id": "data", "name": "Data", "description": "Reports, exports, analytics and data pipelines."},
    {"id": "platform", "name": "Platform", "description": "Servers, databases, queues, deployments and networking."}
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
| `/problems/not-found` | 404 | There is no such triage, action or address |
| `/problems/method-not-allowed` | 405 | The address exists, but not for this method |
| `/problems/stale-version` | 409 | Somebody changed the triage or action after you loaded it |
| `/problems/not-reviewable` | 409 | The triage is not awaiting review |
| `/problems/not-retryable` | 409 | The triage or action has not failed |
| `/problems/not-decidable` | 409 | The action is not waiting for a person |
| `/problems/ticket-not-ready` | 409 | The alert was approved before its ticket was done |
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

An action that fails is not an HTTP error either. Its `error` has one of these
codes:

| `code` | Meaning |
|---|---|
| `tracker_unavailable` | The ticket system did not answer in time or had a problem, three times in a row |
| `tracker_refused` | The ticket system said no, for example because of the token |
| `tracker_changed` | The action was planned for another ticket system than the app uses now |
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

An action has its own status and version:

```
waiting -> queued -> running -> done
        -> declined          -> failed -> queued      (retry)
```

An action that needs no approval starts as `queued`. One thread runs the actions
one at a time. If the server stops, it finishes the `queued` and `running` ones
at the next start.

## What happens in a run

1. **extract**: one model call reads the report and picks exact quotes. Code
   looks up every quote. If one is not in the report, the model gets one more
   try.
2. **duplicates**: SQLite searches past reports for the same words. If any are
   close enough, one model call decides which of them, at most 5, are the same
   problem. Code ignores any id that was not on that list.
3. **assess**: one model call suggests the team, components, causes and next
   steps. It only sees quotes that passed the lookup.
4. **check**: code removes causes without evidence, accepts only a
   configured team, and applies the severity table in
   `src/bug_triage/triage/policy.py`.

That makes 2 model calls when no past report is close, and 3 when one is. A
quote that had to be tried again adds one more. Code stops a run that asks for
more than 4. When a call does not get through, the OpenAI SDK
repeats the HTTP request at most 2 times, so the number of requests can be
higher than the number of calls.

## Duplicates

The search is SQLite's own full-text search (FTS5). It leaves out the triage
itself, rejected triages and triages that have no result yet. A past report must
share at least 3 words with the new one, not counting very common words. Otherwise
the model is not asked. The index is updated in the same transaction as the triage, so the two
cannot drift apart.

I did not add embeddings. They would add a paid call per report, a second index
to keep in step and another thing to explain, and I have no evidence that they
would find more. Word search does miss duplicates that use different words, such
as "cannot pay" and "checkout is down". To decide, I would take a set of report
pairs that people marked as duplicates and measure how often the true duplicate
is among the 5 candidates (recall at 5). If embeddings find clearly more of them
than word search on the same pairs, they are worth adding.

## Severity

The model only reports facts. The first line that fits decides:

| Severity | Facts |
|---|---|
| critical | A security breach, or data lost or a core flow broken for most users |
| high | Data lost or a core flow broken for some users, or for an unknown number |
| medium | Something else is broken, with or without a workaround |
| low | Cosmetic or minor |
| medium | The report has no quote that shows the impact, so a person should judge |

The core flows are sign in, search, checkout, payment and orders.

## Teams

The default list is in `src/bug_triage/triage/policy.py`. To use your own, set
`TEAMS_FILE` to a JSON file with a list of `id`, `name` and `description`.

## Actions

Code plans the actions, never the model. They are saved in the same transaction
as the approval, so neither can exist without the other.

| Action | Planned when |
|---|---|
| `create_ticket` | No duplicate has a ticket yet |
| `comment_on_ticket` | A duplicate already has a ticket |
| `alert_team` | The severity is high or critical. It comes with one of the two above |

An action runs without asking only if all of this is true:

- it is not an alert
- the severity is low or medium
- the triage has a team
- every duplicate already has a ticket

The rules use the values after the corrections of the reviewer. They are in
`src/bug_triage/triage/actions.py`.

**What is sent.** The summary, severity, team, causes, next steps and checked
quotes, not the whole report. These texts can come from anyone who can file a
bug, so an invisible space (U+200B) is put after characters that could notify
people, hide text or make links, such as the `@` in `@name`.

**Never twice.** Each attempt first looks for the id of the action in the ticket
system. If an answer got lost after the ticket was made, the next attempt finds
that ticket instead of making another. Timeouts, status 429 and server errors get
3 attempts. Everything else fails at once, and a person can retry it.

**Where tickets go.** By default into the practice tracker, a few tables in the
same database, with names such as `PT-1`. Nothing leaves your computer. For real
issues on GitHub, set these three and restart:

```
TICKETS=github
GITHUB_TOKEN=...
GITHUB_REPO=owner/name
```

The token needs permission to write issues in that one repository. An alert is a
comment and the label `urgent`. The id of the action goes into each issue and
comment as an HTML comment, which GitHub does not show on the page. An action that was
planned for one tracker is never sent to another.

## Secrets in reports

Before a report or feedback is saved or sent, likely secrets are replaced with
`[HIDDEN]`: known key and token formats, private keys, passwords in URLs,
authorization and cookie headers, and values after labels such as `password=`.

This is a safety net with holes. It misses secrets without a known format or
label, and it does not look for names or other personal data. Take secrets out
before you paste a report.
