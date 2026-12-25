/** The ticket steps after an approval, in memory. Time moves only on a read. */
import { invalid, json, notFound, problem } from "./answers.js";

const URGENT = ["critical", "high"];

function writeBody({ summary, severity, causes, actions, evidence }) {
  const list = (title, lines) =>
    lines.length > 0 ? [`${title}\n${lines.map((line) => `- ${line}`).join("\n")}`] : [];
  return [
    summary,
    `Severity: ${severity.value}`,
    ...list("Likely causes", causes.map((cause) => cause.text)),
    ...list("Next steps", actions),
    ...list("From the report", evidence.map((item) => `"${item.quote}"`)),
  ].join("\n\n");
}

export function createMockActions({ stepMs, now, stamp }) {
  const actions = new Map();
  let actionCount = 0;
  let ticketCount = 0;

  const ofTriage = (id) => [...actions.values()].filter((action) => action.triage_id === id);
  const ticketStep = (id) => ofTriage(id).find((action) => action.kind !== "alert_team");
  const ticketOf = (id) => {
    const step = ticketStep(id);
    return step?.status === "done" ? step.ticket : null;
  };

  function move(action, status, what, by, note = null) {
    action.status = status;
    action.version += 1;
    action.updated_at = stamp();
    action.events.push({ at: stamp(), what, by, note });
  }

  function add(triage, { kind, reason, runsAlone, title, body, ticket = null }) {
    actionCount += 1;
    const action = {
      id: `act_${actionCount.toString(16).padStart(12, "0")}`,
      triage_id: triage.id,
      version: 1,
      kind,
      status: runsAlone ? "queued" : "waiting",
      reason,
      title,
      body,
      ticket,
      error: null,
      attempts: 0,
      events: [{ at: stamp(), what: "planned", by: "rules", note: null }],
      created_at: stamp(),
      updated_at: stamp(),
      hidden: {
        queuedAt: now(),
        failsLeft: triage.report.includes("[ticket-fail]") ? 1 : 0,
        staleLeft: triage.report.includes("[ticket-stale]") ? 1 : 0,
      },
    };
    actions.set(action.id, action);
  }

  function plan(triage) {
    const { result } = triage;
    const urgent = URGENT.includes(result.severity.value);
    const tickets = result.duplicates.map(({ id }) => ticketOf(id));
    const ticket = tickets.find(Boolean) ?? null;

    let reason = "It is not urgent and has a team, so it goes ahead by itself.";
    if (tickets.includes(null)) reason = "A similar report has no ticket yet, so have a look first.";
    if (!result.team) reason = "It has no team yet, so have a look first.";
    if (urgent) reason = "This is urgent, so a person checks it first.";
    add(triage, {
      kind: ticket ? "comment_on_ticket" : "create_ticket",
      reason,
      runsAlone: !urgent && result.team !== null && !tickets.includes(null),
      title: result.title,
      body: writeBody(result),
      ticket,
    });
    if (urgent) {
      add(triage, {
        kind: "alert_team",
        reason: "Alerts interrupt people, so a person always decides.",
        runsAlone: false,
        title: `Urgent: ${result.title}`,
        body: `${result.team?.name ?? "Whoever is on duty"}, please look at this soon.\n\n${result.summary}`,
      });
    }
  }

  function finish(action) {
    if (action.kind === "create_ticket") {
      ticketCount += 1;
      action.ticket = { ref: `PT-${ticketCount}`, url: null };
    }
    const alert = ofTriage(action.triage_id).find((other) => other.kind === "alert_team");
    if (alert && alert !== action) {
      alert.ticket = action.ticket;
      alert.version += 1;
    }
    move(action, "done", "done", "app");
  }

  function advance(action) {
    const elapsed = now() - action.hidden.queuedAt;
    if (action.status === "queued" && elapsed >= stepMs / 2) {
      action.attempts += 1;
      move(action, "running", "started", "app");
    }
    if (action.status !== "running" || elapsed < stepMs * 1.5) return;
    if (action.hidden.failsLeft > 0) {
      action.hidden.failsLeft -= 1;
      action.error = { code: "tracker_unavailable", message: "The ticket system did not answer in time." };
      move(action, "failed", "failed", "app", action.error.message);
    } else {
      finish(action);
    }
  }

  function show({ hidden, ...visible }) {
    return structuredClone(visible);
  }

  function list(triageId) {
    const items = ofTriage(triageId);
    items.forEach(advance);
    return items.map(show);
  }

  function queue(action, what) {
    action.error = null;
    action.hidden.queuedAt = now();
    move(action, "queued", what, "person");
  }

  function decide(action, { decision, version }) {
    if (!["approve", "decline"].includes(decision)) return invalid("decision", "Unknown decision.");
    if (action.hidden.staleLeft > 0) {
      action.hidden.staleLeft -= 1;
      action.version += 1;
      action.reason = "Someone else had a look at this just now.";
    }
    if (action.status !== "waiting") {
      return problem(409, "not-decidable", "Already decided", "This step is not waiting for a decision.");
    }
    if (version !== action.version) {
      return problem(409, "stale-version", "This step changed", "Load it again, then decide.");
    }
    if (decision === "decline") {
      move(action, "declined", "declined", "person");
      if (action.kind !== "alert_team") {
        ofTriage(action.triage_id)
          .filter((other) => other.status === "waiting")
          .forEach((alert) => move(alert, "declined", "declined", "app", "There is no ticket to point to."));
      }
      return json(201, show(action));
    }
    if (action.kind === "alert_team" && ticketStep(action.triage_id).status !== "done") {
      return problem(409, "ticket-not-ready", "The ticket comes first", "Approve this after its ticket is done.");
    }
    queue(action, "approved");
    return json(201, show(action));
  }

  function change(id, what, body) {
    const action = actions.get(id);
    if (!action) return notFound("step");
    advance(action);
    if (what === "decisions") return decide(action, body);
    if (action.status !== "failed") {
      return problem(409, "not-retryable", "Nothing to retry", "Only a failed step can be tried again.");
    }
    queue(action, "retried");
    return json(202, show(action));
  }

  return { plan, list, change };
}
