export const isActive = ({ status }) => status === "queued" || status === "running";

export const KIND_WORDS = {
  create_ticket: { title: "Open a ticket", yes: "Yes, open it" },
  comment_on_ticket: { title: "Add a note to the earlier ticket", yes: "Yes, add it" },
  alert_team: { title: "Let the team know it is urgent", yes: "Yes, let them know" },
};

export const ACTION_STATUS_WORDS = {
  waiting: "Needs your OK",
  queued: "Up next",
  running: "Happening now",
  done: "Done",
  failed: "Did not work",
  declined: "Left out",
};

export const kindWords = (kind) => KIND_WORDS[kind] ?? { title: kind, yes: "Yes, go ahead" };

/** One sentence per step that moved since `before`, for screen readers. */
export function describeProgress(before, items) {
  if (before === null) return "";
  const known = new Map(before.map((item) => [item.id, item.status]));
  return items
    .filter((item) => known.get(item.id) !== item.status)
    .map((item) => `${kindWords(item.kind).title}: ${ACTION_STATUS_WORDS[item.status].toLowerCase()}.`)
    .join(" ");
}

/** An alert points at a ticket, so it cannot go out before the ticket is done. */
export const waitsForTicket = (action, items) =>
  action.kind === "alert_team" &&
  items.some((other) => other.kind !== "alert_team" && other.status !== "done");

/** Without a ticket there is nothing to point at, so a waiting alert goes too. */
export const takesAlertAlong = (action, items) =>
  action.kind !== "alert_team" &&
  items.some((other) => other.kind === "alert_team" && other.status === "waiting");

const EVENT_WORDS = {
  planned: "Planned",
  approved: "Approved",
  declined: "Left out",
  started: "Started",
  done: "Finished",
  failed: "Did not work",
  retried: "Tried again",
};

const BY_WORDS = { rules: "by the rules", person: "by a person", app: "by the app" };

export const describeEvent = ({ what, by }) =>
  `${EVENT_WORDS[what] ?? what} ${BY_WORDS[by] ?? ""}`.trim();
