import { useEffect, useRef } from "react";

import ReportText from "./ReportText.jsx";

const NO_EVIDENCE = [];

/** The original report. It scrolls inside itself so the page stays put. */
export default function ReportPanel({ report, evidence, activeIds, panelRef, onBack }) {
  const scroller = useRef(null);

  useEffect(() => {
    const box = scroller.current;
    const mark = box.querySelector("mark[data-active]");
    if (!mark) return;
    const offset = mark.getBoundingClientRect().top - box.getBoundingClientRect().top;
    box.scrollTo?.({ top: box.scrollTop + offset - box.clientHeight / 3 });
  }, [activeIds]);

  return (
    <div className="report-panel">
      <h2 id="report-title" ref={panelRef} tabIndex={-1}>
        The original report
      </h2>
      <div className="report-scroll" ref={scroller} tabIndex={0} role="region" aria-labelledby="report-title">
        <ReportText report={report} evidence={evidence ?? NO_EVIDENCE} activeIds={activeIds} />
      </div>
      {onBack && (
        <button type="button" className="text-button back-to-answer" onClick={onBack}>
          Back to the answer
        </button>
      )}
    </div>
  );
}
