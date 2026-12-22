import { locate } from "../src/lib/highlight.js";

const STEP_NAMES = ["extract", "duplicates", "assess", "check"];

export const SEVERITIES = [
  { value: "critical", description: "A core flow is down for everyone, or data is at risk." },
  { value: "high", description: "A core flow fails for many people and there is no easy way around it." },
  { value: "medium", description: "Something is broken, but there is a way around it." },
  { value: "low", description: "A small annoyance with little effect on anyone's work." },
];

export const TEAMS = [
  { id: "payments", name: "Payments", description: "Checkout, cards and refunds." },
  { id: "identity", name: "Identity", description: "Sign in, accounts and passwords." },
  { id: "web", name: "Web", description: "Pages, layout and the browser side." },
  { id: "platform", name: "Platform", description: "Servers, deploys and shared services." },
];

const CANNED = [
  {
    match: "PaymentGatewayClient",
    title: "Checkout fails with HTTP 500 after v2.14",
    summary:
      "Some customers get an error when they place an order. It started with this morning's v2.14 release.",
    severity: { value: "high", reason: "A core flow fails for many people and there is no reliable way around it." },
    team: "payments",
    components: ["PaymentGatewayClient", "payments-service"],
    causes: [
      {
        text: "The new timeout key may be missing in production, which leaves the payment client without a value it needs.",
        quotes: ["read the gateway timeout from a new config key payments.gateway.timeout"],
      },
    ],
    actions: [
      "Set payments.gateway.timeout in production, or roll back v2.14.",
      "Place a test order with a saved card.",
      "Make the service refuse to start when the key is missing.",
    ],
    quotes: [
      ["About 30% of checkout attempts are failing", "impact"],
      ["checkout attempts are failing according to the dashboard", "impact"],
      ["NullPointerException at PaymentGatewayClient.charge", "component"],
      ["customers clicking 'Place order' get an HTTP 500", "context"],
    ],
    open_questions: ["Is the new key set in production?", "Do new cards fail too, or only saved ones?"],
    dropped_evidence: 1,
  },
  {
    match: "reset their password",
    title: "People cannot log in after resetting their password",
    summary: "Anyone who resets their password gets an error the next time they log in.",
    severity: { value: "high", reason: "A core flow fails for many people and there is no easy way around it." },
    team: "identity",
    components: ["auth-api"],
    causes: [
      {
        text: "The move of reset tokens to Postgres may have left the login without a matching user.",
        quotes: ["Password reset tokens were moved from Redis to Postgres last week"],
      },
      { text: "The login does not check whether it found a user.", quotes: ["'NoneType' object has no attribute 'id'"] },
    ],
    actions: ["Check that new reset tokens point at a real user.", "Handle a missing user in login with a clear message."],
    quotes: [
      ["Reported by 12 customers since yesterday", "impact"],
      ["Service: auth-api", "component"],
      ["cannot log in afterwards", "context"],
    ],
    open_questions: ["Can people who did not reset their password still log in?"],
    dropped_evidence: 0,
  },
  {
    match: "overlaps the footer",
    title: "Save button overlaps the footer on small phones",
    summary: "On very narrow screens the footer covers part of the Save changes button.",
    severity: { value: "low", reason: "A small annoyance, and saving still works after a scroll." },
    team: "web",
    components: ["account settings page"],
    causes: [],
    actions: ["Give the settings page enough space above the footer at 360 px and below."],
    quotes: [
      ["Changes still save if you scroll a bit", "impact"],
      ["account settings page", "component"],
    ],
    open_questions: [],
    dropped_evidence: 0,
  },
];

function fallback(report) {
  const firstLine = report.trim().split("\n")[0];
  return {
    title: Array.from(firstLine).slice(0, 80).join(""),
    summary: "The report describes a problem, but leaves out most of the details.",
    severity: { value: "medium", reason: "Something is broken, but the report does not say how many people it affects." },
    team: null,
    components: [],
    causes: [],
    actions: ["Ask the reporter what they expected to happen and what they saw instead."],
    quotes: [[firstLine, "context"]],
    open_questions: ["Who is affected, and since when?"],
    dropped_evidence: 0,
  };
}

export function makeResult(report, note) {
  const canned = CANNED.find((item) => report.includes(item.match)) ?? fallback(report);
  const evidence = [];
  const cite = (quote, supports) => {
    const span = locate(report, quote);
    if (!span) return null;
    const id = `e${evidence.length + 1}`;
    evidence.push({ id, quote, ...span, supports });
    return id;
  };
  canned.quotes.forEach(([quote, supports]) => cite(quote, supports));
  const team = TEAMS.find(({ id }) => id === canned.team);

  return {
    title: canned.title,
    summary: canned.summary,
    severity: { ...canned.severity },
    team: team ? { id: team.id, name: team.name } : null,
    components: canned.components,
    causes: canned.causes.map(({ text, quotes }) => ({
      text,
      evidence_ids: quotes.map((quote) => cite(quote, "cause")).filter(Boolean),
    })),
    actions: note ? [`Look into the reviewer's point: ${note}`, ...canned.actions] : canned.actions,
    evidence,
    dropped_evidence: canned.dropped_evidence,
    duplicates: [],
    open_questions: canned.open_questions,
    corrected_fields: [],
  };
}

export const newSteps = () => STEP_NAMES.map((name) => ({ name, status: "pending" }));
