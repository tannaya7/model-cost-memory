import { describe, expect, it } from "vitest";
import { dayLabel } from "./format";

describe("dayLabel", () => {
  it("never writes Invalid Date: no date gives no label", () => {
    expect(dayLabel("")).toBe("");
    expect(dayLabel(undefined as unknown as string)).toBe("");
    expect(dayLabel("not a date")).toBe("");
  });
  it("writes a short day for a real date", () => {
    expect(dayLabel("2026-12-01")).toMatch(/^(1 Dec|Dec 1)$/);
  });
});
