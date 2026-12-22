/**
 * Decide which evidence sits behind each part of the answer.
 *
 * Causes name their evidence. The rest is matched by what a quote supports,
 * and anything left over goes with the summary so that no quote is hidden.
 */
export function groupEvidence(result) {
  const { evidence, causes } = result;
  const byCause = causes.map((cause) =>
    evidence.filter((item) => cause.evidence_ids.includes(item.id)),
  );
  const urgency = evidence.filter((item) => item.supports === "impact");
  const owner = evidence.filter((item) => item.supports === "component");
  const used = new Set([...byCause.flat(), ...urgency, ...owner]);
  const summary = evidence.filter((item) => !used.has(item));

  return { summary, urgency, owner, byCause };
}
