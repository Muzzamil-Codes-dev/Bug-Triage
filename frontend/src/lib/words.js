export const WORKING_STATUSES = ["queued", "running"];

export const isWorking = (status) => WORKING_STATUSES.includes(status);

export const STATUS_WORDS = {
  queued: "In the queue",
  running: "Being read",
  awaiting_review: "Ready for you",
  approved: "Approved",
  rejected: "Rejected",
  failed: "Needs another try",
};

export const SEVERITY_WORDS = {
  critical: "Critical",
  high: "High",
  medium: "Medium",
  low: "Low",
};

export const STEP_WORDS = {
  extract: { doing: "Reading the report closely", done: "Read the report" },
  duplicates: {
    doing: "Looking for similar reports",
    done: "Looked for similar reports",
  },
  assess: {
    doing: "Working out how urgent it is and who should take it",
    done: "Worked out urgency and owner",
  },
  check: {
    doing: "Checking every quote against the report",
    done: "Checked the quotes",
  },
};

export const stepWords = (name) =>
  STEP_WORDS[name] ?? { doing: name, done: name };

export function formatTime(iso) {
  return new Date(iso).toLocaleString(undefined, {
    day: "numeric",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
  });
}

/** A title and a sentence a person can act on, for any failed request. */
export function explainError(error) {
  if (error.unreachable) {
    return {
      title: "The server is not answering",
      text: "It may be restarting, or your connection may have dropped. Nothing you typed is lost. Give it a moment and try again.",
    };
  }
  if (error.status === 404) {
    return {
      title: "This triage is not here",
      text: "The link may be mistyped, or the triage may have been removed.",
    };
  }
  if (error.status === 422) {
    const details = error.fields.map((field) => field.message).join(" ");
    return {
      title: "Something needs a small fix",
      text: details || error.detail || "Check what you entered and try again.",
    };
  }
  if (error.status >= 500 || !error.status) {
    return {
      title: "Something went wrong on the server",
      text: "This is not your fault. Nothing you typed is lost, so please try again.",
    };
  }
  return {
    title: error.title || "That did not work",
    text: error.detail || "Please try again.",
  };
}
