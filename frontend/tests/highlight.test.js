import { describe, expect, it } from "vitest";

import { locate, splitByEvidence } from "../src/lib/highlight.js";

const pieces = (report, evidence) =>
  splitByEvidence(report, evidence).map(({ text, ids }) => [text, ids]);

describe("splitByEvidence", () => {
  it("marks the exact words", () => {
    expect(pieces("Pay is down now", [{ id: "e1", start: 7, end: 11 }])).toEqual([
      ["Pay is ", []],
      ["down", ["e1"]],
      [" now", []],
    ]);
  });

  it("counts an emoji before the quote as one character", () => {
    expect(pieces("😅👍 Pay is down", [{ id: "e1", start: 10, end: 14 }])).toEqual([
      ["😅👍 Pay is ", []],
      ["down", ["e1"]],
    ]);
  });

  it("gives overlapping words both ids", () => {
    const evidence = [
      { id: "a", start: 0, end: 4 },
      { id: "b", start: 2, end: 6 },
    ];
    expect(pieces("abcdef", evidence)).toEqual([
      ["ab", ["a"]],
      ["cd", ["a", "b"]],
      ["ef", ["b"]],
    ]);
  });

  it("ignores spans that do not fit and never loses text", () => {
    const evidence = [
      { id: "long", start: 1, end: 99 },
      { id: "empty", start: 1, end: 1 },
      { id: "none", start: null, end: null },
    ];
    expect(pieces("abc", evidence)).toEqual([["abc", []]]);
    expect(pieces("", [])).toEqual([]);
  });
});

describe("locate", () => {
  it("returns code point offsets that splitByEvidence can use", () => {
    const report = "🐌 slow page";
    const span = locate(report, "slow");
    expect(span).toEqual({ start: 2, end: 6 });
    expect(pieces(report, [{ id: "e1", ...span }])[1]).toEqual(["slow", ["e1"]]);
    expect(locate(report, "fast")).toBeNull();
  });
});
