import { formatTime } from "../lib/words.js";

const DECISION_WORDS = {
  approve: "Approved",
  reject: "Rejected",
  revise: "Sent back",
};

export default function ReviewHistory({ reviews }) {
  if (reviews.length === 0) return null;
  return (
    <section className="history">
      <h2>What reviewers said</h2>
      <ol>
        {reviews.map((review) => (
          <li key={`${review.version}-${review.created_at}`}>
            <strong>{DECISION_WORDS[review.decision]}</strong>{" "}
            <time dateTime={review.created_at}>{formatTime(review.created_at)}</time>
            {review.feedback && <p>{review.feedback}</p>}
          </li>
        ))}
      </ol>
    </section>
  );
}
