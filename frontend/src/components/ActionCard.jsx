import { useEffect, useId, useRef, useState } from "react";

import { ACTION_STATUS_WORDS, describeEvent, kindWords } from "../lib/actions.js";
import { explainError, formatTime } from "../lib/words.js";
import Notice from "./Notice.jsx";

const PREVIEW_WORDS = { done: "What was sent", declined: "What was left out" };

function Ticket({ ticket }) {
  const words = `Ticket ${ticket.ref}`;
  // Only web addresses become links. Anything else stays plain text.
  const isWebPage = /^https?:\/\//i.test(ticket.url ?? "");
  return <p className="action-ticket">{isWebPage ? <a href={ticket.url}>{words}</a> : words}</p>;
}

function Problem({ problem }) {
  if (problem.stale) {
    return (
      <Notice title="This step changed while you were reading">
        Your choice was not saved. The latest is on this page now.
      </Notice>
    );
  }
  const { title, text } = explainError(problem.error);
  return (
    <Notice tone="error" title={title}>
      {text}
    </Notice>
  );
}

/** Yes or no to one step. Leaving it out is final, so that asks once more. */
function Decision({ action, needsTicket, dropsAlert, busy, titleId, onDecide }) {
  const [confirming, setConfirming] = useState(false);
  const confirmRef = useRef(null);
  const declineRef = useRef(null);
  const wasConfirming = useRef(false);

  useEffect(() => {
    if (confirming) confirmRef.current.focus();
    else if (wasConfirming.current) declineRef.current.focus();
    wasConfirming.current = confirming;
  }, [confirming]);

  if (confirming) {
    return (
      <div className="confirm">
        <p>
          Leave this out? {dropsAlert && "The message to the team goes with it. "}
          You cannot bring it back afterwards.
        </p>
        <div className="button-row">
          <button
            type="button"
            ref={confirmRef}
            className="button danger"
            aria-describedby={titleId}
            aria-disabled={busy}
            onClick={() => onDecide("decline")}
          >
            {busy ? "Leaving it out..." : "Yes, leave it out"}
          </button>
          <button type="button" className="button" onClick={() => setConfirming(false)}>
            Go back
          </button>
        </div>
      </div>
    );
  }

  return (
    <>
      {needsTicket && <p className="quiet">You can approve this once the ticket is done.</p>}
      <div className="button-row">
        {!needsTicket && (
          <button
            type="button"
            className="button primary"
            aria-describedby={titleId}
            aria-disabled={busy}
            onClick={() => onDecide("approve")}
          >
            {busy ? "One moment..." : kindWords(action.kind).yes}
          </button>
        )}
        <button
          type="button"
          ref={declineRef}
          className="button quiet-danger"
          aria-describedby={titleId}
          aria-disabled={busy}
          onClick={() => !busy && setConfirming(true)}
        >
          Leave it out
        </button>
      </div>
    </>
  );
}

/** One step after an approval: what it is, what it sends and how it went. */
export default function ActionCard({
  action,
  needsTicket,
  dropsAlert,
  busy,
  problem,
  onDecide,
  onRetry,
}) {
  const { kind, status, version } = action;
  const titleId = useId();
  const headingRef = useRef(null);
  const wasUsed = useRef(false);

  // The button that was pressed goes away with the old state. Stay on this card.
  useEffect(() => {
    if (!wasUsed.current) return;
    wasUsed.current = false;
    if (document.activeElement === document.body) headingRef.current.focus();
  }, [status, version]);

  const use = (act) => {
    wasUsed.current = true;
    act();
  };

  return (
    <li className="action" data-status={status}>
      <div className="action-top">
        <h3 id={titleId} ref={headingRef} tabIndex={-1}>
          {kindWords(kind).title}
        </h3>
        <span className="status" data-status={status}>
          {ACTION_STATUS_WORDS[status] ?? status}
        </span>
      </div>
      <p>{action.reason}</p>
      {action.ticket && <Ticket ticket={action.ticket} />}
      {status === "failed" && action.error && <p className="field-problem">{action.error.message}</p>}

      {/* Open while someone has to decide: they should see what they agree to. */}
      <details open={status === "waiting"}>
        <summary>{PREVIEW_WORDS[status] ?? "What will be sent"}</summary>
        <div className="preview-text">
          <strong>{action.title}</strong>
          <p>{action.body}</p>
        </div>
      </details>

      {problem && <Problem problem={problem} />}
      {status === "waiting" && (
        <Decision
          action={action}
          needsTicket={needsTicket}
          dropsAlert={dropsAlert}
          busy={busy}
          titleId={titleId}
          onDecide={(decision) => use(() => onDecide(decision))}
        />
      )}
      {status === "failed" && (
        <button
          type="button"
          className="button primary"
          aria-describedby={titleId}
          aria-disabled={busy}
          onClick={() => use(onRetry)}
        >
          {busy ? "Starting again..." : "Try again"}
        </button>
      )}

      <details>
        <summary>What happened so far</summary>
        <ol className="action-events">
          {action.events.map((event, index) => (
            <li key={index}>
              <span>{describeEvent(event)}</span>{" "}
              <time dateTime={event.at}>{formatTime(event.at)}</time>
              {event.note && <p>{event.note}</p>}
            </li>
          ))}
        </ol>
      </details>
    </li>
  );
}
