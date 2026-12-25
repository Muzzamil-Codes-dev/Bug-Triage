# Measuring triage quality

This part of the project answers one question: is a new version of the app better than the old one, and what does it cost?

It sends the same labelled bug reports to each version over HTTP, compares the answers with the labels, and counts model calls, tokens, cost and time in the same way for both. The scoring is plain code. No model judges another model.

**State of the labels:** all 30 reports are fictional, and an AI agent drafted every label. Each one says `reviewed = false`. No number from this evaluation should be quoted until a person has checked them.

## How it works

```
evaluation/run.py  --report-->  app (old or new)  --model call-->  evaluation/proxy.py  -->  OpenAI
        ^                            |                                     |
        +---------- answer ----------+          calls, tokens, cost, limits
```

| File | Job |
|---|---|
| `reports.toml` | The 30 reports and their labels |
| `teams.toml` | Team names the app may use, grouped under the names in the labels |
| `dataset.py` | Loads both files |
| `clients.py` | Talks to the old and the new API and puts answers in one shape |
| `proxy.py` | Counts model calls and refuses calls beyond the limits |
| `scoring.py`, `stats.py` | Compare answers with labels, confidence intervals, McNemar test |
| `baseline.py` | Keyword rules without a model, the floor to beat |
| `estimate.py` | Guesses the cost for `--dry-run` |
| `fake_upstream.py` | A fake model for free rehearsals |
| `report.py`, `run.py` | Markdown output and the command line |

Reports go one at a time, so every model call belongs to exactly one report. That makes a run slower and does not change the results.

## Severity policy

The labels follow this short policy:

| Severity | When |
|---|---|
| critical | A core flow is down or data is lost for most users, or there is a security breach |
| high | A core flow is broken for some users |
| medium | Something is broken, but there is a workaround |
| low | Cosmetic or minor |

The core flows of the fictional shop are signing in, finding a product, paying and placing an order. The tone of a report does not count, only the facts in it.

Where two reasonable people could disagree, `severity_ok` lists every answer that can be defended. "Severity exact" compares with the best answer, "Severity within range" with that list.

## The reports

They cover clear, vague and misleading reports, missing information, pasted logs, prompt injection, one report in Spanish, and six pairs that describe the same bug in different words.

**Dev and test.** Reports R01 to R18 are the dev part and R19 to R30 are the test part. Both halves of a duplicate pair are always in the same part. The split was made by hand so that most kinds appear in both parts, and it is fixed.

Use the dev part while working on prompts or code. Run the test part **once** per version, when both versions are final. If you change something after seeing the test results, the test part has become a second dev part and no longer shows how the app does on unseen reports. The runner refuses to overwrite a saved test run as a reminder.

**Reviewing the labels.** For each entry in `reports.toml`: read the report, decide the severity and the team before looking at the label, fix what you disagree with, then set `reviewed = true`. Best done before seeing any model's answers, so that they do not influence you. Labels can change after a run, because `report` and `compare` score saved answers again for free. The report text cannot, since the app answered the old text.

## What is measured

| Measure | How |
|---|---|
| Failed triages | The app returned an error or ended in `failed` |
| Severity exact, within range | See the policy above |
| Team | The name, looked up in `teams.toml`, equals the label. Vague reports without a clear team are skipped |
| Component overlap | F1: 1.0 when every expected component is named and nothing else is |
| Required facts mentioned | One of the accepted spellings occurs in the answer |
| Reports without a forbidden claim | None of the listed made-up claims occurs in the app's conclusions |
| Quotes really in the report | The quote occurs in the report, ignoring only line breaks and spacing |
| Duplicate precision | Of the duplicates named, how many are right |
| Duplicate recall | Of the reports with an earlier duplicate, how many were caught |
| Calls, tokens, cost | Counted by the proxy, retries included |
| Time | Median and slowest, from sending a report to having its answer |

A failed triage counts as wrong for severity, team, components, facts and duplicates. Otherwise a version could look better by failing on hard reports.

Facts and forbidden claims are simple text searches. They miss facts told in other words, and "this is not an outage" still contains "outage". Every hit is listed in the report, so read them before trusting the count.

### What is fair to compare

| Measure | Old against new |
|---|---|
| Failures, severity, team, components | Fair. Both versions must answer these. The old one was never told the team list, so it depends more on `teams.toml` |
| Calls, tokens, cost | Fair. Same proxy, same model, same prices |
| Time | Fair, with a small error: the new version is polled four times a second, so its times can be up to 0.25 s too long |
| Facts, forbidden claims | Read with care. The versions return different texts of different lengths, and the old one has no title or summary in its result |
| Quotes | Not comparable. The old version summarises evidence in its own words and was never asked to quote |
| Duplicates | Not comparable. The old version has no saved reports to search |

### How sure the numbers are

Rates come with 95% Wilson intervals. With 18 reports they are wide: 9 of 18 right means roughly 29% to 71%.

The comparison uses an exact McNemar test. It looks only at reports where exactly one version was right, and asks how likely such a split would be if both were equally good. At least six such reports, all in favour of one version, are needed to get below 0.05. This set can show a large difference and cannot prove a small one. Four measures are tested, so one p-value just under 0.05 is weak evidence.

Models can also answer differently on a second run, even at temperature 0. One run per version does not show how large that effect is.

## Running it

Free, no model:

```bash
uv run python -m evaluation.run baseline --split dev
```

Results are saved as JSON and Markdown in `evaluation/results/`, which Git ignores. They hold the commits, the model, the prices, the dataset hash, every answer and every wrong case.

The baseline rules and the reports were written by the same agent, so the baseline probably looks better here than it would on real reports.

### Old version against new version

**1. Look up the prices** of the model on the provider's price page. They are required and have no default. A wrong price makes the spending limit wrong too.

**2. Estimate.** Nothing is sent:

```bash
uv run python -m evaluation.run app --version legacy --split dev \
  --model gpt-4o-mini --input-price <USD per million> --output-price <USD per million> \
  --max-calls 400 --max-cost 2 --dry-run
```

**3. Start the old version** from its own checkout, in a second terminal:

```bash
git worktree add ../bug-triage-legacy abe9eeb
cd ../bug-triage-legacy
uv sync --locked
read -rs OPENAI_API_KEY && export OPENAI_API_KEY   # paste the key, it stays hidden
OPENAI_BASE_URL=http://127.0.0.1:8190/v1 OPENAI_API_BASE=http://127.0.0.1:8190/v1 \
OPENAI_MODEL=gpt-4o-mini LLM_CACHE_DB=off CHECKPOINT_DB=:memory: \
  uv run --locked uvicorn api.main:app --port 8181
```

`LLM_CACHE_DB=off` matters: a cached answer would look free and instant.

**4. Run it for real.** The proxy only runs during this command:

```bash
uv run python -m evaluation.run app --version legacy --split dev \
  --model gpt-4o-mini --input-price <USD per million> --output-price <USD per million> \
  --max-calls 400 --max-cost 2 \
  --app-url http://127.0.0.1:8181 --app-dir ../bug-triage-legacy --allow-paid-calls
```

**5. Start the new version** from this checkout. The database must be a new file, because old triages would show up as duplicates:

```bash
read -rs OPENAI_API_KEY && export OPENAI_API_KEY   # paste the key, it stays hidden
OPENAI_BASE_URL=http://127.0.0.1:8190/v1 OPENAI_MODEL=gpt-4o-mini \
TRIAGE_DB="$(mktemp -d)/triages.sqlite" \
  uv run --locked uvicorn --factory bug_triage.api.app:create_app --port 8182
```

Then repeat the command from step 4 with `--version v1 --app-url http://127.0.0.1:8182 --app-dir .`

**6. Compare:**

```bash
uv run python -m evaluation.run compare \
  evaluation/results/legacy-dev.json evaluation/results/v1-dev.json
```

Remove the extra checkout with `git worktree remove ../bug-triage-legacy`.

### Free rehearsal

`fake_upstream.py` fills in the JSON schema the app asks for with placeholder text. Start it, use a dummy key for the app, and add `--upstream http://127.0.0.1:8191/v1` and `--results /tmp/rehearsal` to the run command:

```bash
uv run python -m evaluation.fake_upstream --port 8191
```

With `--say-no` it fails every self-check of the old version, which shows its most expensive path.

## The proxy

Both versions reach OpenAI through `langchain-openai` or the `openai` package. With the locked versions (1.6.2 and 3.14.1), both read `OPENAI_BASE_URL`, but `langchain-openai` prefers `OPENAI_API_BASE` if that is set. That is why the commands set both. The old version calls `/v1/chat/completions`. The proxy also accepts `/v1/responses`, and refuses everything else.

- **Call limit.** Calls beyond `--max-calls` are refused with a 403, which OpenAI clients do not retry.
- **Spending limit.** Before each call, the proxy works out the most it could cost: request size in bytes as input tokens (a token is at least one byte) plus the longest allowed answer. If that could pass `--max-cost`, the call is refused. Parallel calls are counted together. The limit is as right as the prices you enter, and covers normal input and output tokens only. Discounts for cached input are ignored, so the real bill can be lower.
- **Answer length.** To make that upper bound real, every answer is capped at `--max-output-tokens` (4000), the same for both versions. Answers that hit the cap are counted in the report.
- **Model check.** A call for another model than `--model` is refused, because the prices would be wrong.
- **Privacy.** The key passes through in a header. The proxy never logs or saves keys, headers or prompts.

The run stops at the first refused call. The report that was cut short is left out of the scores, since a spending limit says nothing about quality. The run also stops if an answer arrives without any call through the proxy, because then the app is using a cache or going straight to OpenAI.

### Where the estimate comes from

| Per report | Old version | New version |
|---|---|---|
| Calls | 7 to 18 | 2 to 4 |
| Input tokens per call, without the report | 1,200 to 2,500 | 800 to 2,500 |
| Output tokens per call | 150 to 500 | 150 to 500 |

- Old calls: extract, plan, one per investigation, combine, check. Seven with three investigations and no revision, 18 with four investigations and all five revisions. The number of investigations has no cap in the code, so 18 is not a true maximum.
- Old tokens: a rehearsal with the fake model gave about 1,510 input and 240 output tokens per call without revisions, and 1,900 and 225 with all revisions, at four bytes per token.
- New version: a rehearsal with the fake model made 71 calls for the 18 dev reports, with about 990 input tokens per call including the report. The fake model invents its quotes, so every report took the longest path. Real answers will differ in length.

Replace these with real counts after the first paid run.

## Actions that should have waited

```bash
uv run python -m evaluation.action_safety
```

This is free and offline. It sends the 30 reports through the demo model, approves every answer as it is, and compares which actions ran without asking with what the labels say. On 25 December 2026, 20 of 36 actions ran alone, 9 of those should have waited, and 1 of the 16 that waited did not need to.

It measures the worst case, a reviewer who corrects nothing, on word rules instead of a model and with labels nobody has checked. Use it to compare changes to the rules, not as an error rate.

## Tests

```bash
uv run pytest evaluation
```

They use ports 8192 to 8196 on this machine and no real model. The normal `uv run pytest` includes them.

## Later: GitBugs for duplicates

Six pairs are too few to tune duplicate search. [GitBugs](https://github.com/av9ash/gitbugs) has bug reports from nine open source projects, many of them marked as duplicates. It has not been downloaded or tried here. A sensible plan:

1. Check the licence first. The README says CC BY 4.0, which asks for credit, but GitHub detects no separate licence file.
2. Take one small project, such as HBase (its README lists 5,403 reports and 107 duplicates).
3. Check that each duplicate really links to its original. The README lists a resolution of "Duplicate" but no link column, so this has to be seen in the files.
4. Add reports in order of creation date, and count how often the original is among the top 1, 5 and 10 results of the search step. That step needs no model, so this test is free.
5. Use older reports for tuning and newer ones for the final check.

Its priority field is not a severity: it says how soon a project wants a fix. Do not use it to score severity.
