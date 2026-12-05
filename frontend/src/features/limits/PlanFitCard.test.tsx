import { afterEach, describe, expect, it, vi } from "vitest";
import { screen } from "@testing-library/react";
import { renderWithProviders } from "../../test/render";
import { PlanFitCard } from "./PlanFitCard";

afterEach(() => vi.unstubAllGlobals());
const json = (b: unknown) => new Response(JSON.stringify(b), { status: 200, headers: { "content-type": "application/json" } });

describe("is your plan the right size", () => {
  it("shows the verdict in plain words with the share used in each finished week, and names no other plan", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => json([{
      limit_id: "l1", name: "Weekly", state: "UNDER_USED", average_share: 0.25, peak_share: 0.3,
      message: "In the last 2 periods you used at most 30% of Weekly (about 25% on average). A smaller plan might be enough. An estimate from your recorded use.",
      windows: [{ start: "2026-11-03T00:00:00Z", end: "2026-11-10T00:00:00Z", share_used: 0.2 }, { start: "2026-11-10T00:00:00Z", end: "2026-11-17T00:00:00Z", share_used: 0.3 }],
    }])));
    renderWithProviders(<PlanFitCard />);
    expect(await screen.findByText("Weekly: You may not need this much")).toBeInTheDocument();
    expect(screen.getByText(/A smaller plan might be enough/)).toBeInTheDocument();
    expect(screen.getByText("20%")).toBeInTheDocument();
    expect(screen.getByText("30%")).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/Claude|Max plan|Pro plan|ChatGPT|Codex/);
  });
  it("renders nothing when there is no usage limit", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => json([])));
    renderWithProviders(<PlanFitCard />);
    await new Promise((r) => setTimeout(r, 50));
    expect(screen.queryByTestId("plan-fit")).toBeNull();
  });
});
