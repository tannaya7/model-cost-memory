import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { TrendSpark } from "./TrendSpark";

const pts = (vals: number[]) => vals.map((v, i) => ({ day: `2026-11-${String(i + 1).padStart(2, "0")}`, spend_usd: v, calls: 1 }));
const flat = Array.from({ length: 14 }, () => 10);

describe("TrendSpark", () => {
  it("says in words where the spend went, with no magenta line when nothing spiked", () => {
    const { container } = render(<TrendSpark trend={{ points: pts([...flat.slice(0, 13), 12]), spike: false }} />);
    expect(screen.getByRole("img", { name: "Spend over the last 14 days: from $10.00 to $12.00 a day." })).toBeInTheDocument();
    expect(container.querySelector('[data-part="trend-spike"]')).toBeNull();
  });
  it("highlights the last 3 days when higher than usual", () => {
    const { container } = render(<TrendSpark showWords trend={{ points: pts([...flat.slice(0, 11), 40, 45, 50]), spike: true }} />);
    expect(container.querySelector('[data-part="trend-spike"]')).not.toBeNull();
    expect(screen.getAllByText(/The last 3 days are higher than usual/).length).toBeGreaterThan(0);
  });
  it("draws nothing without a trend or with fewer than 2 days", () => {
    const a = render(<TrendSpark trend={null} />);
    expect(a.container.firstChild).toBeNull();
    const b = render(<TrendSpark trend={{ points: pts([5]), spike: false }} />);
    expect(b.container.firstChild).toBeNull();
  });
  it("copes with an all-zero series", () => {
    render(<TrendSpark trend={{ points: pts([0, 0, 0]), spike: false }} />);
    expect(screen.getByRole("img")).toBeInTheDocument();
  });
});
