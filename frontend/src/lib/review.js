const sameList = (a, b) =>
  a.length === b.length && a.every((item, index) => item === b[index]);

/** Only the edits that differ from the current result. */
export function changedFields(result, edits) {
  const changes = {};
  if (edits.severity && edits.severity !== result.severity.value) {
    changes.severity = edits.severity;
  }
  if (edits.team && edits.team !== result.team?.id) {
    changes.team = edits.team;
  }
  if (edits.components && !sameList(edits.components, result.components)) {
    changes.components = edits.components;
  }
  return changes;
}

/** The request body for a review. The API takes corrections only on approve. */
export function buildReview(decision, triage, draft) {
  const changes = changedFields(triage.result, draft.edits);
  const sendChanges = decision === "approve" && Object.keys(changes).length > 0;
  return {
    decision,
    version: triage.version,
    feedback: draft.feedback.trim() || null,
    corrections: sendChanges ? changes : null,
  };
}
