import Notice from "./Notice.jsx";

const NOTE_WORDS = {
  approved: "Your note, in case you want to use it elsewhere:",
  rejected: "Your note, in case you want to use it elsewhere:",
};

/** Shown when a decision was made on a version that is no longer current. */
export default function StaleNotice({ status, note }) {
  const canDecideAgain = status === "awaiting_review";
  return (
    <Notice title="This triage changed while you were reading">
      <p>
        Your decision was not saved.{" "}
        {canDecideAgain
          ? "The latest version is on this page now and your note is still here. Have a look and decide again."
          : "The latest version is on this page now."}
      </p>
      {note && !canDecideAgain && (
        <p>
          {NOTE_WORDS[status] ?? "Your note is kept for when it is ready:"} <q>{note}</q>
        </p>
      )}
    </Notice>
  );
}
