/**
 * Split a report into pieces so each piece knows which evidence covers it.
 *
 * The API counts Unicode code points, while JavaScript strings count UTF-16
 * units (an emoji is one code point but two units), so all slicing is done on
 * an array of code points. Overlapping quotes give pieces with several ids.
 */
export function splitByEvidence(report, evidence) {
  const points = Array.from(report);
  const spans = evidence.filter(
    ({ start, end }) =>
      Number.isInteger(start) &&
      Number.isInteger(end) &&
      start >= 0 &&
      start < end &&
      end <= points.length,
  );
  const cuts = [
    ...new Set([0, points.length, ...spans.flatMap((s) => [s.start, s.end])]),
  ].sort((a, b) => a - b);

  return cuts.slice(0, -1).map((from, index) => {
    const to = cuts[index + 1];
    return {
      start: from,
      text: points.slice(from, to).join(""),
      ids: spans.filter((s) => s.start <= from && s.end >= to).map((s) => s.id),
    };
  });
}

/** Code point offsets of the first match of `quote`, or null. */
export function locate(report, quote) {
  const index = report.indexOf(quote);
  if (index === -1) return null;
  const start = Array.from(report.slice(0, index)).length;
  return { start, end: start + Array.from(quote).length };
}
