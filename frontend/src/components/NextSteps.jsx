import { useActions } from "../hooks/useActions.js";
import { takesAlertAlong, waitsForTicket } from "../lib/actions.js";
import { explainError } from "../lib/words.js";
import ActionCard from "./ActionCard.jsx";
import Notice from "./Notice.jsx";

const TRACKER_WORDS = {
  practice: "Practice mode: tickets stay inside this app and nobody gets a message.",
  github: "Tickets go to GitHub.",
};

/** The steps that follow an approval, with a person in charge of risky ones. */
export default function NextSteps({ triageId }) {
  const { items, tracker, error, reconnecting, busy, problems, reload, decide, retry } =
    useActions(triageId);
  const failure = error && explainError(error);

  return (
    <section className="next-steps" aria-labelledby="next-steps-title">
      <h2 id="next-steps-title">What happens next</h2>
      {items === null && !error && <p role="status">Looking up the next steps...</p>}
      {items?.length === 0 && (
        <p>Nothing was planned for this one. If someone should know about it, pass it on yourself.</p>
      )}
      {items?.length > 0 && (
        <>
          {TRACKER_WORDS[tracker] && <p className="quiet">{TRACKER_WORDS[tracker]}</p>}
          <ol className="actions">
            {items.map((action) => (
              <ActionCard
                key={action.id}
                action={action}
                needsTicket={waitsForTicket(action, items)}
                dropsAlert={takesAlertAlong(action, items)}
                busy={Boolean(busy[action.id])}
                problem={problems[action.id]}
                onDecide={(decision) => decide(action, decision)}
                onRetry={() => retry(action)}
              />
            ))}
          </ol>
        </>
      )}
      {reconnecting && (
        <p className="quiet" role="status">
          Lost touch with the server. Still trying, no need to reload.
        </p>
      )}
      {failure && (
        <>
          <Notice tone="error" title={failure.title}>
            {failure.text}
          </Notice>
          <button type="button" className="button primary" onClick={reload}>
            Try again
          </button>
        </>
      )}
    </section>
  );
}
