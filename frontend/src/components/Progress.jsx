import { useEffect } from "react";

import { announce } from "../lib/announce.js";
import { stepWords } from "../lib/words.js";
import Ladybird from "./Ladybird.jsx";

/** Where the ladybird stands, from 0 (not started) to 1 (all steps done). */
export function distanceWalked(steps) {
  if (steps.length === 0) return 0;
  const done = steps.filter((step) => step.status === "done").length;
  const running = steps.some((step) => step.status === "running") ? 0.5 : 0;
  return Math.min((done + running) / steps.length, 1);
}

export default function Progress({ triage, headingRef, reconnecting }) {
  const { steps, status, result } = triage;
  const current = steps.find((step) => step.status === "running");
  const doing =
    status === "queued" || !current
      ? "Waiting for its turn"
      : stepWords(current.name).doing;

  useEffect(() => announce(doing), [doing]);

  return (
    <section className="progress" aria-labelledby="progress-title">
      <h1 id="progress-title" ref={headingRef} tabIndex={-1}>
        {result ? "Taking another look" : "Reading your report"}
      </h1>
      <p className="lead">{doing}.</p>
      <div className="trail" aria-hidden="true">
        <Ladybird className="walker" style={{ "--walked": distanceWalked(steps) }} />
      </div>
      <ol className="steps">
        {steps.map((step) => (
          <li key={step.name} data-status={step.status}>
            {step.status === "done" ? stepWords(step.name).done : stepWords(step.name).doing}
            <span className="visually-hidden">
              {{ done: ", done", running: ", happening now", failed: ", did not work" }[step.status] ?? ", to do"}
            </span>
          </li>
        ))}
      </ol>
      <p className="quiet">
        {reconnecting
          ? "Lost touch with the server. Still trying, no need to reload."
          : "You can leave this page. It will be waiting in your inbox."}
      </p>
    </section>
  );
}
