# Ticket actions: design and plan

**Goal:** an approved triage turns into action in a ticket system, with a person in control of anything risky.

**Why:** today an approved triage stays in the app. The hard part of a real deployment is acting safely on somebody else's system, so that is what this adds.

## Behaviour

When a person approves a triage, code (never the model) plans its actions. They are saved in the same transaction as the approval, so neither can exist without the other.

| Action | Planned when |
|---|---|
| `create_ticket` | No duplicate has a ticket yet |
| `comment_on_ticket` | A duplicate already has a ticket. Replaces `create_ticket` |
| `alert_team` | Severity is high or critical. Always comes with one of the two above |

An action runs without asking only if every one of these holds. Otherwise it waits for a person, with the reason shown.

- It is not `alert_team`
- Severity is low or medium
- The triage has a team
- There is no duplicate that still lacks a ticket

## Approaches considered

1. **Saved actions, run by one background worker (chosen).** Survives a restart and shows failures. More code than a direct call.
2. Call the ticket system inside the approval request. Short, but a slow or failed call would lose the action or the approval.
3. A queue such as Celery. Right for many servers, too much for one process and one SQLite file.

## Contract (backend and frontend build against this)

```
Action {
  id: "act_…", triage_id, version: int,
  kind: "create_ticket" | "comment_on_ticket" | "alert_team",
  status: "waiting" | "queued" | "running" | "done" | "failed" | "declined",
  reason: str,            // plain sentence: why it ran alone or why it waits
  title: str, body: str,  // exactly what will be sent
  ticket: { ref: str, url: str | null } | null,  // target, or the one created
  error: { code: str, message: str } | null,
  attempts: int,
  events: [{ at, what: "planned"|"approved"|"declined"|"started"|"done"|"failed"|"retried",
             by: "rules"|"person"|"app", note: str | null }],
  created_at, updated_at
}
GET  /api/v1/triages/{id}/actions    200 { items: [Action], tracker: "practice" | "github" }
POST /api/v1/actions/{id}/decisions  { decision: "approve" | "decline", version } -> 201 Action
POST /api/v1/actions/{id}/retry      no body -> 202 Action
```

Problems use the existing problem+json format: 404 unknown, 409 stale version / not waiting / not failed / alert approved before its ticket is done, 422 bad body. A triage that is not approved has an empty list.

## Rules for running

- One worker thread runs actions one at a time. `start()` queues again whatever was `queued` or `running`.
- The action id is the idempotency key. A tracker looks for that key before it creates anything, on every attempt, so a timeout after a successful create does not make a second ticket.
- Temporary errors (timeout, 429, 5xx) get 3 attempts with a short, injectable wait. Refusals (401, 403, 404, 422) fail at once. A failed action can be retried by a person.
- Declining the ticket action also declines a waiting alert, because it has nothing to point to.
- Never log titles, bodies or tokens. Errors shown to people never include a response body.

## Trackers

- `practice` (default): a table in the same SQLite file, refs like `PT-1`, url null. No network.
- `github`: Issues through REST, on only when `TICKETS=github`, `GITHUB_TOKEN` and `GITHUB_REPO=owner/name` are set; a missing one is a clear start-up error. A hidden marker comment in the body holds the key. Look it up by listing issues or comments with `since`, not by search, which lags. An alert is a comment plus the label `urgent`. Break `@name` so nobody is notified by text from a report. Tests use a fake HTTP transport, never the network.
- The body holds the summary, severity, causes, next steps and checked quotes, not the whole report.

## Tasks and owners

**Backend** (`src/`, `tests/`, `evaluation/`, `.env.example`, `docs/api.md`), 4 commits at most:
1. `triage/actions.py`: models, `plan_actions` and `needs approval` rules. Test every combination of severity, team, duplicate and kind: no action that must wait may run alone.
2. Store (atomic with approval), practice tracker, action service and worker. Test: restart while running, timeout after create, two people deciding at once, failure and retry.
3. API routes, settings, wiring, `docs/api.md`.
4. GitHub tracker, and `evaluation/action_safety.py`: over the 30 labelled reports with the offline model, count actions that ran alone although the label says they should wait. Print the real count, whatever it is.

**Frontend** (`frontend/`), 2 commits at most:
5. API client, mock server, hook that polls only while something is queued or running.
6. "What happens next" section on an approved triage: each action in plain words, what will be sent, approve, decline, try again, history. Keyboard, screen reader and phone friendly, in the existing soft style.

**Lead:** review, README, fixes, 3 commits at most including this file.

## Review focus

- Old databases without the actions table must open and work.
- Triages approved before this feature show an empty list, not an error.
- Double click on approve runs the action once.
- Report text with markdown, HTML or `@names` cannot fake a marker or notify people.
- Stopping the server mid-action leaves it to be finished at the next start.
