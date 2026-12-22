import { useMemo } from "react";

import { splitByEvidence } from "../lib/highlight.js";

/** The report as plain text, with evidence marked. React escapes the text. */
export default function ReportText({ report, evidence, activeIds }) {
  const pieces = useMemo(
    () => splitByEvidence(report, evidence),
    [report, evidence],
  );

  return (
    <div className="report-text">
      {pieces.map(({ start, text, ids }) =>
        ids.length === 0 ? (
          <span key={start}>{text}</span>
        ) : (
          <mark
            key={start}
            data-active={ids.some((id) => activeIds.includes(id)) || undefined}
          >
            {text}
          </mark>
        ),
      )}
    </div>
  );
}
