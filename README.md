# Bug Triage

Paste a messy bug report and get back what is wrong, how urgent it is and who should take it. Every answer shows the exact words of the report it rests on, and a person makes the final call. An approved bug then becomes a ticket.

![The home page, with a box to paste a bug report](docs/images/home.png)

## Try it without a key

You need [uv](https://docs.astral.sh/uv/) and [Node.js](https://nodejs.org).

```bash
TRIAGE_DEMO=1 uv run bug-triage-project
```

This builds the UI, starts the server on <http://127.0.0.1:8000> and opens it. Demo mode uses simple word rules instead of a model, so it shows how the app works and not how good the answers are.

For real answers, copy `.env.example` to `.env`, put your OpenAI key in it and run `uv run bug-triage-project`. Each report then costs a few model calls.

### Send tickets to GitHub

Off by default. Set these in `.env`, with a token that may only write issues in that one repository:

```
TICKETS=github
GITHUB_TOKEN=...
GITHUB_REPO=owner/name
```

## How it works

```
report -> read it -> look for similar reports -> suggest an answer -> check it -> a person decides -> ticket
           model       search, then model           model            code                          code
```

1. The model reads the report and picks quotes. Code looks up every quote in the report and drops the ones that are not there.
2. SQLite searches past reports. The model is only asked about duplicates when something close turns up.
3. The model suggests a team, the parts involved, likely causes and next steps. It only sees quotes that passed the check.
4. Code removes causes without a quote, accepts only teams on the list and sets the urgency from a short table.
5. A person approves, corrects, rejects or sends it back with a note.
6. After an approval, code plans the next steps: open a ticket, or comment on the one a duplicate already has, and alert the team if it is urgent.

A run makes 2 or 3 model calls, and code stops it at 4.

## Decisions I can explain

**Plain functions, not an agent framework.** My first version used LangGraph with a planner, parallel workers and a model that graded the result. One report took 7 to 18 model calls. The steps never really changed, so now they are ordinary functions called in order.

**Rules live in code, not in the prompt.** Asking a model not to invent evidence does not stop it. Looking the quote up does. The same goes for urgency: the model reports facts, such as whether a core flow is broken and for how many people, and a table in [`policy.py`](src/bug_triage/triage/policy.py) decides.

**Two people cannot overwrite each other.** In the first version a decision could be lost without anyone noticing. Now every triage has a version number, and a decision on an old version is refused. The page then shows the latest answer and keeps what you typed.

**Rules decide what may run alone.** A ticket opens without asking only if the urgency is low or medium, a team is set and no similar report is still without a ticket. Everything else waits for a person, and an alert always does. The model has no say in this.

**One approval, one ticket.** The planned steps are saved together with the approval, and a worker looks for its own earlier ticket before it creates one. I killed the app right after it made a ticket and before it could note that down. After the restart it finished the step, and there was still one ticket.

**Word search before embeddings.** Finding duplicates uses the search built into SQLite. It misses reports that describe the same bug in different words. I would add embeddings once I can measure that they find more.

## Does it work?

I don't know yet how good the answers are. I built an evaluation that sends 30 labelled reports to the old and the new version and counts right answers, model calls and cost. I have not run it with a real model, and the labels are drafts that still need checking. So I only claim what the tests show: the checks, the review flow and the limits work.

I also counted how often a ticket opens that should have waited. I sent the same 30 reports through the offline demo model and approved every answer without correcting it. **9 of the 20 tickets that opened alone should have waited**, going by the draft labels. The rules did what they say, but the urgency was too low or a duplicate was missed. The demo model is only word rules, so this says nothing about a real one. It does show what the approval is for, and the page now asks you to check the urgency and team first.

[docs/evaluation.md](docs/evaluation.md) explains the measurements and what they cannot show.

## Limits

- There is no login. The server only listens on your own computer unless you change `HOST`.
- Reports go to OpenAI. The app hides common kinds of secrets first, but it misses some, and it does not hide names. Take them out before you paste.
- A quote that exists can still be a poor reason. The check proves the words are there, not that the conclusion is right.
- Run one server process per database.
- Tickets are practice ones, kept in the app's own database, unless you turn on GitHub.
- GitHub Issues is tested against a stand-in, not the real service. Try it on a throwaway repository first.
- A ticket holds quotes from the report, so do not point it at a public repository.

## Working on it

```bash
uv run pytest
uv run ruff check .
npm test --prefix frontend
```

The tests use no key and make no paid calls. To change the UI without the server, run `npm run dev:mock --prefix frontend`. To use both with live reload, run these in two terminals:

```bash
uv run uvicorn --factory bug_triage.api.app:create_app --reload
```

```bash
npm run dev --prefix frontend
```

| Folder | What is in it |
|---|---|
| `src/bug_triage/triage` | The steps, the checks and the rules |
| `src/bug_triage/api` | The web API, described in [docs/api.md](docs/api.md) |
| `src/bug_triage/adapters` | OpenAI, the demo model, SQLite and the ticket systems |
| `frontend` | The React pages |
| `evaluation` | The labelled reports and the comparison |

All settings are listed in [`.env.example`](.env.example).
