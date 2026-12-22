import { explainError } from "../lib/words.js";
import { Link } from "../router.jsx";
import Notice from "./Notice.jsx";

export function FailedBanner({ triage, headingRef, retrying, retryError, onRetry }) {
  const problem = retryError && explainError(retryError);
  return (
    <section className="banner" data-tone="failed">
      <h1 ref={headingRef} tabIndex={-1}>
        This one did not finish
      </h1>
      <p className="lead">
        {triage.error?.message ?? "Something stopped partway through."}
      </p>
      <p>Your report is saved, so there is nothing to paste again.</p>
      {problem && (
        <Notice tone="error" title={problem.title}>
          {problem.text}
        </Notice>
      )}
      <button type="button" className="button primary" aria-disabled={retrying} onClick={onRetry}>
        {retrying ? "Starting again..." : "Try again"}
      </button>
    </section>
  );
}

export function DecidedBanner({ triage, headingRef }) {
  const approved = triage.status === "approved";
  const { team } = triage.result;
  const owner = team
    ? `This one belongs to ${team.name}.`
    : "No team has been picked for this one.";
  return (
    <section className="banner" data-tone={triage.status}>
      <h1 ref={headingRef} tabIndex={-1}>
        {approved ? "Approved, nice work" : "Rejected and put away"}
      </h1>
      <p className="lead">
        {approved
          ? `${owner} Nobody has been messaged, so pass it on when you are ready.`
          : "No further work will happen on this triage."}
      </p>
      <div className="button-row">
        <Link to="/" className="button primary">
          Triage another
        </Link>
        <Link to="/inbox" className="button">
          Back to the inbox
        </Link>
      </div>
    </section>
  );
}
