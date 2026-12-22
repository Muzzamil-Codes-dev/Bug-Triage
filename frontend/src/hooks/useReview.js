import { useState } from "react";

import { getTriage, retryTriage, reviewTriage } from "../api.js";
import { announce } from "../lib/announce.js";
import { buildReview, changedFields } from "../lib/review.js";
import { explainError } from "../lib/words.js";
import { useDraft } from "./useDraft.js";

const EMPTY_DRAFT = { feedback: "", edits: {} };
const DECIDED_WORDS = {
  approve: "Approved.",
  reject: "Rejected.",
  revise: "Sent back. It is being read again.",
};

/** The draft review of one triage and the calls that act on it. */
export function useReview(triage, id, replace) {
  const [draft, setDraft, clearDraft] = useDraft(`bug-triage-review-${id}`, EMPTY_DRAFT);
  const [busy, setBusy] = useState(null);
  const [error, setError] = useState(null);
  const [wasStale, setWasStale] = useState(false);

  const changes = triage?.result ? changedFields(triage.result, draft.edits) : {};

  /** Someone else moved it on: show the latest, keep what the person typed. */
  async function loadLatest() {
    replace(await getTriage(id));
    setWasStale(true);
    announce("This triage changed while you were reading. Your decision was not saved.");
  }

  async function act(name, call, onSuccess) {
    if (busy) return;
    setBusy(name);
    setError(null);
    setWasStale(false);
    try {
      const updated = await call();
      onSuccess?.();
      replace(updated);
    } catch (failure) {
      if (failure.status !== 409) {
        setError(failure);
      } else {
        await loadLatest().catch(setError);
      }
    } finally {
      setBusy(null);
    }
  }

  return {
    draft,
    changes,
    busy,
    error,
    reviewError: error && explainError(error),
    wasStale,
    setNote: (feedback) => setDraft({ ...draft, feedback }),
    edit: (edits) => setDraft({ ...draft, edits: { ...draft.edits, ...edits } }),
    undoEdits: () => setDraft({ ...draft, edits: {} }),
    decide: (decision) =>
      act(
        decision,
        () => reviewTriage(id, buildReview(decision, triage, draft)),
        () => {
          clearDraft();
          announce(DECIDED_WORDS[decision]);
        },
      ),
    retry: () => act("retry", () => retryTriage(id)),
  };
}
