/**
 * An in-memory stand-in for the API, for development and tests only.
 * It follows the contract. Time moves only when a triage is read.
 *
 * Words in a report choose what happens:
 *   [fail]   the first run fails, a retry works
 *   [stale]  someone else changes the triage just before the first review
 *   [seen]   the report before this one is about the same bug
 *   [ticket-fail]   the first try at each step fails, a retry works
 *   [ticket-stale]  someone else changes a step just before the first choice
 */
import { SAMPLE_REPORTS } from "../src/samples.js";
import { createMockActions } from "./actions.js";
import { invalid, json, notFound, problem } from "./answers.js";
import { SEVERITIES, TEAMS, makeResult, newSteps } from "./results.js";

const MAX_CHARS = 20000;

export function createMockApi({ stepMs = 1400, now = Date.now, empty = false } = {}) {
  const triages = new Map();
  const keys = new Map();
  let counter = 0;

  const stamp = () => new Date(now()).toISOString();
  const actions = createMockActions({ stepMs, now, stamp });

  function setStatus(triage, status) {
    triage.status = status;
    triage.version += 1;
    triage.updated_at = stamp();
  }

  function enqueue(triage) {
    triage.steps = newSteps();
    triage.error = null;
    triage.hidden.queuedAt = now();
  }

  function create(report) {
    counter += 1;
    const triage = {
      id: `tri_${counter.toString(16).padStart(12, "0")}`,
      status: "queued",
      version: 1,
      report,
      created_at: stamp(),
      updated_at: stamp(),
      steps: [],
      result: null,
      error: null,
      reviews: [],
      hidden: { runs: 0, staleLeft: report.includes("[stale]") ? 1 : 0, note: null },
    };
    enqueue(triage);
    triages.set(triage.id, triage);
    return triage;
  }

  function finish(triage) {
    triage.result = makeResult(triage.report, triage.hidden.note);
    const before = [...triages.values()].filter((other) => other !== triage && other.result).at(-1);
    if (triage.report.includes("[seen]") && before) {
      triage.result.duplicates = [
        { id: before.id, title: before.result.title, reason: "Both describe the same problem." },
      ];
    }
    setStatus(triage, "awaiting_review");
  }

  function advance(triage) {
    if (triage.status !== "queued" && triage.status !== "running") return;
    const elapsed = now() - triage.hidden.queuedAt - stepMs / 2;
    if (elapsed < 0) return;
    if (triage.status === "queued") {
      triage.hidden.runs += 1;
      setStatus(triage, "running");
    }
    const finished = stepMs === 0 ? triage.steps.length : Math.floor(elapsed / stepMs);
    const failsAt = triage.report.includes("[fail]") && triage.hidden.runs === 1 ? 2 : null;
    triage.steps.forEach((step, index) => {
      if (index < finished) step.status = "done";
      else step.status = index === finished ? "running" : "pending";
    });
    if (failsAt !== null && finished >= failsAt) {
      triage.steps.forEach((step, index) => {
        if (index >= failsAt) step.status = index === failsAt ? "failed" : "pending";
      });
      triage.error = {
        code: "model_unavailable",
        message: "The language model did not answer in time. Trying again usually helps.",
      };
      setStatus(triage, "failed");
    } else if (finished >= triage.steps.length) {
      finish(triage);
    }
  }

  function show(triage) {
    const { hidden, ...visible } = triage;
    return structuredClone(visible);
  }

  function post(body, key) {
    const report = body.report;
    if (typeof report !== "string" || !report.trim()) return invalid("report", "The report is empty.");
    if (Array.from(report).length > MAX_CHARS) return invalid("report", "The report is too long.");
    const known = key && keys.get(key);
    if (known && known.report !== report) {
      return problem(422, "idempotency-key-reused", "Key already used", "This key belongs to another report.");
    }
    const triage = known ? triages.get(known.id) : create(report);
    if (key) keys.set(key, { id: triage.id, report });
    return json(202, show(triage), { Location: `/api/v1/triages/${triage.id}` });
  }

  function list(query) {
    const status = query.get("status");
    const limit = Number(query.get("limit") ?? 20);
    if (!(limit >= 1 && limit <= 100)) return invalid("limit", "Choose a limit from 1 to 100.");
    const start = Number(query.get("cursor") ?? 0);
    triages.forEach(advance);
    const all = [...triages.values()].reverse().filter((t) => !status || t.status === status);
    const items = all.slice(start, start + limit).map((t) => ({
      id: t.id,
      status: t.status,
      version: t.version,
      title: t.result?.title ?? null,
      severity: t.result?.severity.value ?? null,
      team: t.result?.team ?? null,
      created_at: t.created_at,
      updated_at: t.updated_at,
    }));
    return json(200, { items, next_cursor: start + limit < all.length ? String(start + limit) : null });
  }

  function applyCorrections(result, corrections) {
    if (corrections.severity) result.severity.value = corrections.severity;
    if (corrections.team) {
      const { id, name } = TEAMS.find((team) => team.id === corrections.team);
      result.team = { id, name };
    }
    if (corrections.components) result.components = corrections.components;
    result.corrected_fields = Object.keys(corrections);
  }

  function review(triage, { decision, version, feedback, corrections }) {
    if (triage.hidden.staleLeft > 0) {
      triage.hidden.staleLeft -= 1;
      triage.version += 2;
      triage.result.summary += " Someone else sent this back once already.";
    }
    if (triage.status !== "awaiting_review") {
      return problem(409, "not-reviewable", "Not ready for review", `This triage is ${triage.status}.`);
    }
    if (version !== triage.version) {
      return problem(409, "stale-version", "This triage changed", `You reviewed version ${version}; it is now ${triage.version}.`);
    }
    if (!["approve", "reject", "revise"].includes(decision)) return invalid("decision", "Unknown decision.");
    if (decision === "revise" && !feedback?.trim()) return invalid("feedback", "Say what should change.");
    if (corrections && decision !== "approve") return invalid("corrections", "Corrections go with an approval.");

    triage.reviews.push({ decision, feedback, corrections, version, created_at: stamp() });
    if (decision === "revise") {
      triage.hidden.note = feedback;
      enqueue(triage);
      setStatus(triage, "queued");
    } else {
      if (corrections) applyCorrections(triage.result, corrections);
      setStatus(triage, decision === "approve" ? "approved" : "rejected");
      if (decision === "approve") actions.plan(triage);
    }
    return json(201, show(triage));
  }

  function retry(triage) {
    if (triage.status !== "failed") {
      return problem(409, "not-retryable", "Nothing to retry", "Only a failed triage can be retried.");
    }
    enqueue(triage);
    setStatus(triage, "queued");
    return json(202, show(triage));
  }

  function seed() {
    for (let i = 0; i < 24; i += 1) {
      const triage = create(SAMPLE_REPORTS[i % SAMPLE_REPORTS.length].text);
      const daysAgo = 24 - i;
      triage.created_at = new Date(now() - daysAgo * 86_400_000).toISOString();
      triage.hidden.runs = 1;
      triage.steps.forEach((step) => (step.status = "done"));
      finish(triage);
      if (i % 4 === 1) setStatus(triage, "approved");
      if (i % 4 === 2) setStatus(triage, "rejected");
    }
    const emoji = create("🐌🐌 The search page is so slow 😅\nIt takes ten seconds to show anything.");
    finish(emoji);
    emoji.result.duplicates = [
      { id: "tri_000000000003", title: "Save button overlaps the footer on small phones", reason: "Both came from the same phone." },
    ];
  }
  if (!empty) seed();

  function handle({ method, url, headers = {}, body = null }) {
    const { pathname, searchParams } = new URL(url, "http://mock");
    const path = pathname.replace(/^\/api\/v1/, "");
    if (method === "GET" && path === "/options") {
      return json(200, { severities: SEVERITIES, teams: TEAMS, max_report_chars: MAX_CHARS, demo: true });
    }
    if (path === "/triages") {
      return method === "POST" ? post(body ?? {}, headers["idempotency-key"]) : list(searchParams);
    }
    const [, actionId, change] = path.match(/^\/actions\/([\w-]+)\/(decisions|retry)$/) ?? [];
    if (method === "POST" && actionId) return actions.change(actionId, change, body ?? {});

    const [, id, action] = path.match(/^\/triages\/([\w-]+)(?:\/(reviews|retry|actions))?$/) ?? [];
    const triage = triages.get(id);
    if (!triage) return notFound();
    advance(triage);
    if (method === "POST" && action === "reviews") return review(triage, body ?? {});
    if (method === "POST" && action === "retry") return retry(triage);
    if (action === "actions") return json(200, { items: actions.list(id), tracker: "practice" });
    return json(200, show(triage));
  }

  return { handle };
}
