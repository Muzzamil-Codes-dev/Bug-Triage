import { useId, useRef, useState } from "react";

import { createTriage } from "../api.js";
import { useDraft } from "../hooks/useDraft.js";
import { newKey } from "../lib/keys.js";
import { explainError } from "../lib/words.js";
import { navigate } from "../router.jsx";
import { SAMPLE_REPORTS } from "../samples.js";
import Ladybird from "./Ladybird.jsx";
import Notice from "./Notice.jsx";

const DEFAULT_MAX = 20000;
const WALK_LENGTH = 700;

function problemWith(length, max) {
  if (length === 0) return "Paste a report first, or pick one of the examples.";
  if (length > max) {
    return `That is ${(length - max).toLocaleString()} characters too long. Trim it to the part that matters.`;
  }
  return null;
}

export default function ReportBox({ options, inputRef }) {
  const [report, setReport, clearReport] = useDraft("bug-triage-report", "");
  const [problem, setProblem] = useState(null);
  const [error, setError] = useState(null);
  const [sending, setSending] = useState(false);
  // One key per text, so trying again after a lost answer cannot create a twin.
  const attempt = useRef({ text: null, key: null });
  const problemId = useId();

  const max = options?.max_report_chars ?? DEFAULT_MAX;
  const length = Array.from(report).length;
  const walked = Math.min(length / WALK_LENGTH, 1);

  function change(text) {
    setReport(text);
    setProblem(null);
    setError(null);
  }

  async function submit(event) {
    event.preventDefault();
    if (sending) return;
    const found = problemWith(report.trim() ? length : 0, max);
    setProblem(found);
    if (found) {
      inputRef.current.focus();
      return;
    }

    if (attempt.current.text !== report) {
      attempt.current = { text: report, key: newKey() };
    }
    setSending(true);
    setError(null);
    try {
      const triage = await createTriage(report, attempt.current.key);
      clearReport();
      navigate(`/triages/${triage.id}`);
    } catch (failure) {
      setError(explainError(failure));
      setSending(false);
    }
  }

  return (
    <form className="report-box" onSubmit={submit} noValidate>
      <Ladybird className="walker" style={{ "--walked": walked }} />
      <label htmlFor="report">What went wrong?</label>
      <textarea
        id="report"
        ref={inputRef}
        value={report}
        rows={7}
        placeholder="Paste the whole thing: messages, logs, steps, half sentences."
        aria-invalid={problem ? true : undefined}
        aria-describedby={problemId}
        onChange={(event) => change(event.target.value)}
      />
      <p id={problemId} className={problem ? "field-problem" : "field-help"} role={problem ? "alert" : undefined}>
        {problem ?? "Leave out passwords and customer details."}
      </p>

      <fieldset className="samples">
        <legend>Nothing at hand? Borrow one of these</legend>
        {SAMPLE_REPORTS.map((sample) => (
          <button
            key={sample.id}
            type="button"
            className="sample"
            data-sample={sample.id}
            aria-pressed={report === sample.text}
            onClick={() => change(sample.text)}
          >
            {sample.label}
          </button>
        ))}
      </fieldset>

      {error && (
        <Notice tone="error" title={error.title}>
          {error.text}
        </Notice>
      )}

      <button type="submit" className="button primary big" aria-disabled={sending}>
        {sending ? "Sending it over..." : "Triage this bug"}
      </button>
    </form>
  );
}
