import { useEffect, useRef, useState } from "react";

import { SEVERITY_WORDS } from "../lib/words.js";
import Notice from "./Notice.jsx";
import StaleNotice from "./StaleNotice.jsx";

function describeChanges(changes, teams) {
  const lines = [];
  if (changes.severity) lines.push(`Urgency: ${SEVERITY_WORDS[changes.severity]}`);
  if (changes.team) {
    const team = teams?.find((item) => item.id === changes.team);
    lines.push(`Team: ${team?.name ?? changes.team}`);
  }
  if (changes.components) {
    lines.push(`Parts: ${changes.components.join(", ") || "none"}`);
  }
  return lines;
}

/** Three ways to decide. The note is kept until a decision has gone through. */
export default function ReviewPanel({
  draft,
  changes,
  options,
  busy,
  error,
  wasStale,
  onNote,
  onUndoChanges,
  onDecide,
}) {
  const [noteProblem, setNoteProblem] = useState(false);
  const [confirmingReject, setConfirmingReject] = useState(false);
  const noteRef = useRef(null);
  const confirmRef = useRef(null);
  const changeLines = describeChanges(changes, options.options?.teams);

  useEffect(() => {
    if (confirmingReject) confirmRef.current.focus();
  }, [confirmingReject]);

  function decide(decision) {
    if (busy) return;
    if (decision === "revise" && !draft.feedback.trim()) {
      setNoteProblem(true);
      noteRef.current.focus();
      return;
    }
    onDecide(decision);
  }

  return (
    <section className="review" aria-labelledby="review-title">
      <h2 id="review-title">Does this look right?</h2>
      <p>
        Check the urgency and the team first. Once you approve, a low or medium one can open a
        ticket straight away. Anything more urgent asks you again.
      </p>

      {options.failed && (
        <Notice title="The team and urgency choices did not load">
          You can still decide without them.{" "}
          <button type="button" className="text-button" onClick={options.reload}>
            Load them again
          </button>
        </Notice>
      )}

      {changeLines.length > 0 && (
        <div className="pending-changes">
          <h3>What you changed</h3>
          <ul>
            {changeLines.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
          <p>Saved only if you approve.</p>
          <button type="button" className="text-button" onClick={onUndoChanges}>
            Undo these changes
          </button>
        </div>
      )}

      <label htmlFor="note">A note, if you have one</label>
      <textarea
        id="note"
        ref={noteRef}
        rows={3}
        value={draft.feedback}
        placeholder="For example: this only happens with saved cards, look there first."
        aria-invalid={noteProblem || undefined}
        aria-describedby="note-help"
        onChange={(event) => {
          setNoteProblem(false);
          onNote(event.target.value);
        }}
      />
      <p id="note-help" className={noteProblem ? "field-problem" : "field-help"} role={noteProblem ? "alert" : undefined}>
        {noteProblem
          ? "Say what should be different, then send it back."
          : "Needed only when you send it back."}
      </p>

      {wasStale && <StaleNotice status="awaiting_review" />}
      {error && (
        <Notice tone="error" title={error.title}>
          {error.text}
        </Notice>
      )}

      {confirmingReject ? (
        <div className="confirm">
          <p>Reject this triage? You cannot reopen it afterwards.</p>
          <div className="button-row">
            <button
              type="button"
              ref={confirmRef}
              className="button danger"
              aria-disabled={busy !== null}
              onClick={() => decide("reject")}
            >
              {busy === "reject" ? "Rejecting..." : "Yes, reject it"}
            </button>
            <button
              type="button"
              className="button"
              onClick={() => {
                setConfirmingReject(false);
                noteRef.current.focus();
              }}
            >
              Keep it
            </button>
          </div>
        </div>
      ) : (
        <div className="button-row">
          <button
            type="button"
            className="button primary"
            aria-disabled={busy !== null}
            onClick={() => decide("approve")}
          >
            {busy === "approve"
              ? "Approving..."
              : changeLines.length > 0
                ? "Approve with changes"
                : "Approve"}
          </button>
          <button
            type="button"
            className="button"
            aria-disabled={busy !== null}
            onClick={() => decide("revise")}
          >
            {busy === "revise" ? "Sending back..." : "Send back"}
          </button>
          <button
            type="button"
            className="button quiet-danger"
            aria-disabled={busy !== null}
            onClick={() => setConfirmingReject(true)}
          >
            Reject
          </button>
        </div>
      )}
    </section>
  );
}
