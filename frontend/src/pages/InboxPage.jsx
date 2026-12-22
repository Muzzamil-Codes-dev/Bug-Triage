import { useEffect, useRef } from "react";

import Ladybird from "../components/Ladybird.jsx";
import Notice from "../components/Notice.jsx";
import { useInbox } from "../hooks/useInbox.js";
import { announce } from "../lib/announce.js";
import { SEVERITY_WORDS, STATUS_WORDS, explainError, formatTime } from "../lib/words.js";
import { Link, useViewFocus } from "../router.jsx";

const FILTERS = [["", "Everything"], ...Object.entries(STATUS_WORDS)];

function InboxItem({ item }) {
  const details = [
    item.severity && `${SEVERITY_WORDS[item.severity] ?? item.severity} urgency`,
    item.team?.name,
    formatTime(item.created_at),
  ].filter(Boolean);
  return (
    <li>
      <Link to={`/triages/${item.id}`} className="inbox-item">
        <span className="inbox-title">{item.title ?? "A report still being read"}</span>
        <span className="status" data-status={item.status}>
          {STATUS_WORDS[item.status]}
        </span>
        <span className="inbox-details">{details.join(", ")}</span>
      </Link>
    </li>
  );
}

function EmptyInbox({ filtered }) {
  return (
    <div className="empty">
      <Ladybird />
      <h2>{filtered ? "Nothing here right now" : "A quiet inbox"}</h2>
      <p>
        {filtered
          ? "No triage is in this state. The others are still under Everything."
          : "Reports you triage will gather here, so you can come back to them."}
      </p>
      <Link to={filtered ? "/inbox" : "/"} className="button primary">
        {filtered ? "Show everything" : "Triage your first bug"}
      </Link>
    </div>
  );
}

function InboxList({ status }) {
  const { items, cursor, loading, error, loadMore } = useInbox(status);
  const listRef = useRef(null);
  const shownBefore = useRef(0);

  const count = items?.length ?? 0;
  useEffect(() => {
    const before = shownBefore.current;
    shownBefore.current = count;
    if (count === 0) return;
    announce(before ? `${count - before} more loaded.` : `${count} loaded.`);
    // The button is gone after the last page, so carry on at the first new row.
    if (before && document.activeElement === document.body) {
      listRef.current.children[before]?.querySelector("a").focus();
    }
  }, [count]);

  const problem = error && explainError(error);

  return (
    <>
      {items === null && loading && (
        <div className="loading" role="status">
          <Ladybird />
          <p>Opening the inbox...</p>
        </div>
      )}
      {items?.length === 0 && <EmptyInbox filtered={status !== ""} />}
      {count > 0 && (
        <ul className="inbox-list" ref={listRef}>
          {items.map((item) => (
            <InboxItem key={item.id} item={item} />
          ))}
        </ul>
      )}

      {problem && (
        <>
          <Notice tone="error" title={problem.title}>
            {problem.text}
          </Notice>
          <button type="button" className="button primary" onClick={loadMore}>
            Try again
          </button>
        </>
      )}
      {cursor && !error && (
        <button type="button" className="button load-more" aria-disabled={loading} onClick={() => !loading && loadMore()}>
          {loading ? "Loading more..." : "Show more"}
        </button>
      )}
    </>
  );
}

export default function InboxPage({ status }) {
  const headingRef = useViewFocus("inbox");

  return (
    <div className="inbox">
      <h1 ref={headingRef} tabIndex={-1}>
        Your inbox
      </h1>
      <p className="lead">Every report so far, newest first.</p>

      <nav className="filters" aria-label="Filter by status">
        {FILTERS.map(([value, words]) => (
          <Link
            key={value}
            to={value ? `/inbox?status=${value}` : "/inbox"}
            aria-current={status === value ? "true" : undefined}
          >
            {words}
          </Link>
        ))}
      </nav>

      <InboxList key={status} status={status} />
    </div>
  );
}
