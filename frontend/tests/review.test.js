import { describe, expect, it } from "vitest";

import { buildReview } from "../src/lib/review.js";

const triage = {
  version: 3,
  result: { severity: { value: "high" }, team: { id: "payments" }, components: ["api"] },
};

describe("buildReview", () => {
  it("sends only real differences", () => {
    const edits = { severity: "high", team: "web", components: ["api"] };
    expect(buildReview("approve", triage, { feedback: " ", edits })).toEqual({
      decision: "approve",
      version: 3,
      feedback: null,
      corrections: { team: "web" },
    });
  });

  it("leaves corrections out unless approving", () => {
    const draft = { feedback: "again", edits: { severity: "low" } };
    expect(buildReview("revise", triage, draft).corrections).toBeNull();
    expect(buildReview("reject", triage, draft).corrections).toBeNull();
  });
});
