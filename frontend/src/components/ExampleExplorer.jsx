import { useState } from "react";

import { locate } from "../lib/highlight.js";
import ReportText from "./ReportText.jsx";

const REPORT = `Hi team, checkout is broken since this morning's v2.14 release.

About 30% of customers who press Place order get an error page. Trying again sometimes works.

The log keeps saying: NullPointerException at PaymentGatewayClient.charge

I think the timeout setting moved to a new key in this release, but I am not sure anyone added it in production.`;

const FINDINGS = [
  {
    id: "wrong",
    question: "What is wrong?",
    answer: "Placing an order fails for some customers since v2.14.",
    quote: "checkout is broken since this morning's v2.14 release",
  },
  {
    id: "urgent",
    question: "How urgent is it?",
    answer: "High. People are trying to pay and cannot.",
    quote: "About 30% of customers who press Place order get an error page",
  },
  {
    id: "owner",
    question: "Who should take it?",
    answer: "Payments. The error comes from their code.",
    quote: "NullPointerException at PaymentGatewayClient.charge",
  },
  {
    id: "unknown",
    question: "What is still unknown?",
    answer: "Whether the new setting exists in production. Ask before rolling back.",
    quote: "I am not sure anyone added it in production",
  },
];

const EVIDENCE = FINDINGS.map(({ id, quote }) => ({ id, ...locate(REPORT, quote) }));

/** A hand-written example: point at an answer and its source lights up. */
export default function ExampleExplorer() {
  const [active, setActive] = useState(FINDINGS[0].id);

  return (
    <div className="explorer">
      <ul className="explorer-findings">
        {FINDINGS.map((finding) => (
          <li key={finding.id}>
            <button
              type="button"
              aria-pressed={active === finding.id}
              onPointerEnter={() => setActive(finding.id)}
              onFocus={() => setActive(finding.id)}
              onClick={() => setActive(finding.id)}
            >
              <strong>{finding.question}</strong>
              <span>{finding.answer}</span>
            </button>
          </li>
        ))}
      </ul>
      <figure className="explorer-report">
        <figcaption>The report, as it arrived</figcaption>
        <ReportText report={REPORT} evidence={EVIDENCE} activeIds={[active]} />
      </figure>
    </div>
  );
}
