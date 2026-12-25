import { useEffect, useRef, useState } from "react";

import { DecidedBanner, FailedBanner } from "../components/Banners.jsx";
import Ladybird from "../components/Ladybird.jsx";
import Message from "../components/Message.jsx";
import NextSteps from "../components/NextSteps.jsx";
import Progress from "../components/Progress.jsx";
import ReportPanel from "../components/ReportPanel.jsx";
import ReviewHistory from "../components/ReviewHistory.jsx";
import ReviewPanel from "../components/ReviewPanel.jsx";
import StaleNotice from "../components/StaleNotice.jsx";
import Story from "../components/Story.jsx";
import { useReview } from "../hooks/useReview.js";
import { useTriage } from "../hooks/useTriage.js";
import { announce } from "../lib/announce.js";
import { explainError, isWorking } from "../lib/words.js";
import { Link, useViewFocus } from "../router.jsx";

const NOTHING_SELECTED = { name: null, ids: [] };

function LoadError({ error, onRetry }) {
  const headingRef = useViewFocus("error");
  const { title, text } = explainError(error);
  const missing = error.status === 404;
  return (
    <Message
      title={title}
      headingRef={headingRef}
      actions={
        <>
          {!missing && (
            <button type="button" className="button primary" onClick={onRetry}>
              Try again
            </button>
          )}
          <Link to="/inbox" className={missing ? "button primary" : "button"}>
            Open the inbox
          </Link>
        </>
      }
    >
      {text}
    </Message>
  );
}

export default function TriagePage({ id, options }) {
  const { triage, error, reconnecting, reload, replace } = useTriage(id);
  const review = useReview(triage, id, replace);
  const [selection, setSelection] = useState(NOTHING_SELECTED);
  const reportRef = useRef(null);
  const storyRef = useRef(null);

  const status = triage?.status ?? null;
  const view = isWorking(status) ? "working" : status;
  const headingRef = useViewFocus(view);

  useEffect(() => {
    if (status === "awaiting_review") announce("The answer is ready for you.");
    if (status === "failed") announce("This triage did not finish.");
  }, [status]);

  const title = triage?.result?.title;
  useEffect(() => {
    if (title) document.title = `${title} | Bug Triage`;
  }, [title]);

  if (error) return <LoadError error={error} onRetry={reload} />;
  if (!triage) {
    return (
      <div className="loading" role="status">
        <Ladybird />
        <p>Fetching the triage...</p>
      </div>
    );
  }

  const { result, report, reviews } = triage;
  const canReview = status === "awaiting_review";

  function findInReport() {
    const { matches: isStacked } = window.matchMedia("(max-width: 899px)");
    if (!isStacked) return;
    reportRef.current.focus({ preventScroll: true });
    reportRef.current.scrollIntoView();
  }

  return (
    <div className="triage-page">
      {review.wasStale && !canReview && (
        <StaleNotice status={status} note={review.draft.feedback} />
      )}

      {view === "working" && (
        <Progress triage={triage} headingRef={headingRef} reconnecting={reconnecting} />
      )}
      {status === "failed" && (
        <FailedBanner
          triage={triage}
          headingRef={headingRef}
          retrying={review.busy === "retry"}
          retryError={review.error}
          onRetry={review.retry}
        />
      )}
      {(status === "approved" || status === "rejected") && (
        <DecidedBanner triage={triage} headingRef={headingRef} />
      )}
      {status === "approved" && <NextSteps triageId={id} />}
      {result && (view === "working" || status === "failed") && (
        <p className="earlier">Below is the earlier answer, until a new one is ready.</p>
      )}

      <div className="triage-columns" data-with-story={result ? true : undefined}>
        {result && (
          <div className="answer" ref={storyRef} tabIndex={-1}>
            <Story
              triage={triage}
              options={options.options}
              changes={canReview ? review.changes : {}}
              editable={canReview}
              onEdit={review.edit}
              headingRef={canReview ? headingRef : undefined}
              headingLevel={canReview ? "h1" : "h2"}
              selection={selection}
              onSelect={setSelection}
              onFindInReport={findInReport}
            />
            {canReview && (
              <ReviewPanel
                draft={review.draft}
                changes={review.changes}
                options={options}
                busy={review.busy}
                error={review.reviewError}
                wasStale={review.wasStale}
                onNote={review.setNote}
                onUndoChanges={review.undoEdits}
                onDecide={review.decide}
              />
            )}
            <ReviewHistory reviews={reviews} />
          </div>
        )}
        <ReportPanel
          report={report}
          evidence={result?.evidence}
          activeIds={selection.ids}
          panelRef={reportRef}
          onBack={result ? () => {
            const open = storyRef.current.querySelector(".finding[data-open] .evidence-toggle");
            (open ?? storyRef.current).focus();
          } : null}
        />
      </div>
    </div>
  );
}
