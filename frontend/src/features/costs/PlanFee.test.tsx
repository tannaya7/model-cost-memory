/** The plan-fee allocation panel and the plan-fee field. The server shape is hand-written until the contract has it. */
import { afterEach, describe, expect, it, vi } from "vitest";
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderWithProviders } from "../../test/render";
import { WithProject } from "../../app/project";
import type { Project } from "../../shared/api/types";
import { BillingSection } from "../../screens/Settings";
import { PlanFeePanel } from "./PlanFeePanel";
import type { PlanFee } from "./planFeeApi";

afterEach(() => {
  localStorage.clear();
  vi.unstubAllGlobals();
});

const json = (b: unknown, status = 200) => new Response(JSON.stringify(b), { status, headers: { "content-type": "application/json" } });
const fee = (over: Partial<PlanFee> = {}): PlanFee => ({
  plan_fee_usd_month: 200, pay_mode: "subscription", period_days: 30, fee_for_period_usd: 200, basis: "api_equivalent_share", total_api_equivalent_usd: 50, unpriced_runs: 0, available: true, reason: null,
  items: [
    { job: "invoice-extract", runs: 400, api_equivalent_usd: 30, share: 0.6, allocated_usd: 120 },
    { job: "Unnamed calls", runs: 100, api_equivalent_usd: 20, share: 0.4, allocated_usd: 80 },
  ],
  note: "A share of your fee by usage, not a bill.", ...over,
});

function mountPanel(mode: string, reply: PlanFee) {
  const urls: string[] = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string) => {
    urls.push(url);
    if (url.startsWith("/v1/projects/acme")) return json({ project_id: "acme", name: "Acme", billing_mode: mode });
    return json(reply);
  }));
  renderWithProviders(<WithProject id="acme"><PlanFeePanel days={30} /></WithProject>);
  return urls;
}

describe("plan fee panel", () => {
  it("shows each task's calls, share and plan fee share, a total equal to the fee, the period line and the note", async () => {
    const urls = mountPanel("subscription", fee());
    expect(await screen.findByText("invoice-extract")).toBeInTheDocument();
    expect(urls).toContain("/v1/insights/plan-fee?days=30");
    expect(screen.getByText("What your plan really cost, by AI task")).toBeInTheDocument();
    const rows = screen.getAllByTestId("plan-fee-row");
    expect(rows).toHaveLength(2);
    expect(within(rows[0]).getByText("60%")).toBeInTheDocument();
    expect(within(rows[0]).getByText("$120.00")).toBeInTheDocument();
    expect(within(rows[1]).getByText("Unnamed calls")).toBeInTheDocument();
    expect(within(screen.getByTestId("plan-fee-total")).getByText("$200.00")).toBeInTheDocument();
    expect(screen.getByTestId("plan-fee-period")).toHaveTextContent("Period: last 30 days · plan fee $200.00 a month");
    expect(screen.getByTestId("plan-fee-note")).toHaveTextContent("not a bill");
    expect(screen.queryByTestId("plan-fee-unpriced")).toBeNull();
  });

  it("says how many calls were left out only when some were", async () => {
    mountPanel("both", fee({ unpriced_runs: 3 }));
    expect(await screen.findByTestId("plan-fee-unpriced")).toHaveTextContent("3 calls could not be priced and are left out.");
  });

  it("shows the server's reason, with a link to the fee field when no fee is set", async () => {
    mountPanel("subscription", fee({ available: false, plan_fee_usd_month: null, fee_for_period_usd: null, items: [], reason: "Enter what you pay for your plan." }));
    expect(await screen.findByText("Enter what you pay for your plan.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Enter what you pay for your plan/ })).toHaveAttribute("href", expect.stringContaining("#billing"));
    expect(screen.queryByTestId("plan-fee-row")).toBeNull();
  });

  it("shows a reason without the link when the fee is set but there is nothing to share", async () => {
    mountPanel("subscription", fee({ available: false, items: [], reason: "No priced calls in this period." }));
    expect(await screen.findByText("No priced calls in this period.")).toBeInTheDocument();
    expect(screen.queryByRole("link")).toBeNull();
  });

  it("is hidden, and asks nothing, for a pay-per-use project", async () => {
    const urls = mountPanel("per_use", fee({ available: false, reason: "This view is for subscription plans." }));
    await waitFor(() => expect(urls.some((u) => u.startsWith("/v1/projects/acme"))).toBe(true));
    expect(screen.queryByText("What your plan really cost, by AI task")).toBeNull();
    expect(urls.some((u) => u.includes("plan-fee"))).toBe(false);
  });
});

function account(mode: string, saved: number | null = null) {
  const project = { project_id: "acme", name: "Acme", content_retention_days: 90, store_tool_arguments: false, billing_mode: mode, plan_fee_usd_month: saved, webhook_url: null, retest_allowed: true, retest_monthly_cap_usd: 10, monthly_budget_usd: 50, key_prefix: "mcm_x" } as unknown as Project;
  const patches: unknown[] = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    if (url.startsWith("/v1/projects/acme")) {
      if (method === "PATCH") {
        const body = JSON.parse(String(init?.body));
        patches.push(body);
        Object.assign(project, body);
      }
      return json({ ...project });
    }
    return json([]);
  }));
  return { project, patches };
}
const label = "What you pay for your plan each month (USD)";

describe("plan fee field", () => {
  it("is left out for pay per use", () => {
    const { project } = account("per_use");
    renderWithProviders(<WithProject id="acme"><BillingSection project={project} /></WithProject>);
    expect(screen.queryByLabelText(label)).toBeNull();
  });

  it("saves a valid amount and says so", async () => {
    const { project, patches } = account("subscription");
    const user = userEvent.setup();
    renderWithProviders(<WithProject id="acme"><BillingSection project={project} /></WithProject>);
    expect(screen.getByText("Used only to show what each AI task cost you. You can change or clear it any time.")).toBeInTheDocument();
    await user.type(screen.getByLabelText(label), "200.5");
    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(patches).toEqual([{ plan_fee_usd_month: 200.5 }]));
    expect(await screen.findByText("Plan fee saved: $200.50 a month")).toBeInTheDocument();
  });

  it("rejects a negative or too-large amount without sending anything", async () => {
    const { project, patches } = account("both");
    const user = userEvent.setup();
    renderWithProviders(<WithProject id="acme"><BillingSection project={project} /></WithProject>);
    await user.type(screen.getByLabelText(label), "-5");
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("cannot be negative");
    await user.clear(screen.getByLabelText(label));
    await user.type(screen.getByLabelText(label), "100001");
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("$100,000");
    expect(patches).toHaveLength(0);
  });

  it("clears a saved fee by sending null", async () => {
    const { project, patches } = account("subscription", 200);
    const user = userEvent.setup();
    renderWithProviders(<WithProject id="acme"><BillingSection project={project} /></WithProject>);
    expect(screen.getByLabelText(label)).toHaveValue(200);
    await user.click(screen.getByRole("button", { name: "Clear" }));
    await waitFor(() => expect(patches).toEqual([{ plan_fee_usd_month: null }]));
    expect(await screen.findByText("Plan fee cleared")).toBeInTheDocument();
  });
});
