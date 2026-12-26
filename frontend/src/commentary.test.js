import { expect, test } from "vitest";
import { addLines } from "./commentary.js";

test("lines are kept by ball, and older ones can arrive later", () => {
  const live = addLines({}, [{ seq: 12, text: "Four!" }]);
  expect(addLines(live, [{ seq: 3, text: "Quiet start." }])).toEqual({ 3: "Quiet start.", 12: "Four!" });
});

test("nothing new means no redraw", () => {
  const lines = { 1: "Go" };
  expect(addLines(lines, [])).toBe(lines);
});

test("lines from long-finished games are forgotten", () => {
  expect(addLines({ 1: "old", 700: "recent" }, [{ seq: 1000, text: "new" }])).toEqual({ 700: "recent", 1000: "new" });
});
