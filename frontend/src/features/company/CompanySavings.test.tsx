import { afterEach, describe, expect, it, vi } from "vitest";
import { screen, waitFor } from "@testing-library/react";
import { renderWithProviders } from "../../test/render";
import { CompanySavingsPanel } from "./CompanySavings";

afterEach(() => vi.unstubAllGlobals());
const json = (b: unknown, status = 200) => new Response(JSON.stringify(b), { status, headers: { "content-type": "application/json" } });

describe("where the company could save", () => {
  it("lists each task with its cheaper model and the total, and says it is an estimate", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => json({
      org_id: "o", projects_checked: 2, tasks_checked: 5, total_monthly_saving_usd: 120.5, note: "Each line is an estimate at list prices, not money saved.",
      items: [{ project_id: "p1", project_name: "Support bot", task: "invoice", current_model: "big", recommended_model: "mini", monthly_saving_usd: 120.5, calls_per_month: 3000 }],
    })));
    renderWithProviders(<CompanySavingsPanel orgId="o" />);
    expect(await screen.findByText("Support bot")).toBeInTheDocument();
    expect(screen.getByText(/big → mini, 3,000 calls a month/)).toBeInTheDocument();
    expect(screen.getAllByText(/\$121/).length).toBeGreaterThan(0);
    expect(screen.getByText(/not money saved/)).toBeInTheDocument();
  });
  it("says nothing is proven yet instead of an empty box", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => json({ org_id: "o", projects_checked: 1, tasks_checked: 3, total_monthly_saving_usd: 0, items: [], note: "n" })));
    renderWithProviders(<CompanySavingsPanel orgId="o" />);
    expect(await screen.findByText(/No AI task has a proven cheaper model yet \(3 tasks looked at in 1 project\)/)).toBeInTheDocument();
  });
  it("is left out for someone the server refuses", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => json({ detail: "no" }, 403)));
    renderWithProviders(<CompanySavingsPanel orgId="o" />);
    await waitFor(() => expect(screen.queryByTestId("company-savings")).toBeNull());
  });
});
