import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { stubApi } from "../test/api";
import CompanyTeams from "./CompanyTeams";
import CompanySizing from "./CompanySizing";
import { CountMyUsage } from "../features/teams/components/CountMyUsage";

const ORG = "00000000-0000-0000-0000-0000000000aa";
const base = `/v1/organisations/${ORG}`;
afterEach(() => vi.unstubAllGlobals());

const eng = { team_id: "t-eng", name: "Engineering", plan_name: "Team plan", member_count: 6, session: null, week: null };
const usage = {
  min_group: 5, weeks: 4, cost_basis: "list price",
  teams: [{ ...eng, members_band: "5+", shown: true, requests: 1840, tokens: 5200000, cost_usd: 61.4,
    session: { share_used: null, state: "UNKNOWN" }, week: { share_used: 0.92, state: "AT_RISK", hours_to_reset: 40 }, weekly_trend: [] }],
  hidden: [{ team_id: "t-des", name: "Design", plan_name: "Starter", reason: "fewer than 5 contributing members, totals hidden" }],
};

function mount(path: string, routes: Record<string, unknown>) {
  const calls = stubApi(routes);
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/company/:orgId/teams" element={<CompanyTeams />} />
          <Route path="/company/:orgId/sizing" element={<CompanySizing />} />
          <Route path="/count" element={<CountMyUsage orgId={ORG} />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return calls;
}

describe("teams page", () => {
  it("shows totals for a team of five or more, and only a name and reason for a smaller one", async () => {
    mount(`/company/${ORG}/teams`, { [`${base}/teams/usage`]: usage, [`${base}/teams`]: [eng] });
    expect(await screen.findByRole("heading", { name: "Teams" })).toBeInTheDocument();
    const totals = await screen.findByRole("region", { name: "Team totals" });
    expect(await within(totals).findByText("1,840")).toBeInTheDocument();
    expect(within(totals).getByText("5+ people")).toBeInTheDocument();
    expect(within(totals).getByText("Fewer than 5 contributing members, totals hidden.")).toBeInTheDocument();
    expect(within(totals).getByText(/92% used/)).toBeInTheDocument();
  });

  it("states a team's plan limits as a percent or a size and saves them", async () => {
    const calls = mount(`/company/${ORG}/teams`, { [`${base}/teams/usage`]: usage, [`${base}/teams`]: [eng], [`${base}/teams/t-eng/limits`]: eng });
    const form = await screen.findByRole("form", { name: "Plan for Engineering" });
    await userEvent.type(within(form).getByLabelText(/Weekly percent used now/), "80");
    await userEvent.click(within(form).getByRole("button", { name: "Save plan" }));
    await waitFor(() => expect(calls.some((c) => c.startsWith("PUT") && c.endsWith("/teams/t-eng/limits"))).toBe(true));
  });

  it("creates a team", async () => {
    const calls = mount(`/company/${ORG}/teams`, { [`${base}/teams/usage`]: { ...usage, teams: [], hidden: [] }, [`${base}/teams`]: [] });
    await userEvent.type(await screen.findByLabelText("Team name"), "Support");
    await userEvent.click(screen.getByRole("button", { name: "Add team" }));
    await waitFor(() => expect(calls).toContain(`POST ${base}/teams`));
  });
});

describe("teams page for a member", () => {
  it("hides the forms and shows one friendly line instead of errors", async () => {
    mount(`/company/${ORG}/teams`, {
      "/v1/workspaces": [{ kind: "company", org_id: ORG, name: "Acme", role: "member", project_count: 0, member_count: 3 }],
      [`${base}/teams/usage`]: new Response(JSON.stringify({ detail: "no" }), { status: 403, headers: { "content-type": "application/json" } }),
    });
    expect((await screen.findAllByText("Only company admins can change this.")).length).toBeGreaterThan(0);
    expect(screen.queryByRole("button", { name: "Add team" })).toBeNull();
    expect(screen.queryByRole("alert")).toBeNull();
  });
});

describe("plan sizes page", () => {
  it("shows the suggestion sentence, the honest label and no price", async () => {
    mount(`/company/${ORG}/sizing`, {
      [`${base}/teams/t-eng/sizing`]: {
        team: { team_id: "t-eng", name: "Engineering", plan_name: "Team plan" }, verdict: "upsize", weeks_over_80: 4, weeks_observed: 4, avg_share: 0.92,
        sentence: "Engineering used 92% of its weekly limit in 4 of the last 4 weeks: consider a bigger plan. This is a suggestion from your own totals. Check the provider's current plans and prices.",
        label: "Suggestion, not a measurement", withheld: null,
      },
      [`${base}/teams`]: [eng],
    });
    expect(await screen.findByRole("heading", { name: "Plan sizes" })).toBeInTheDocument();
    expect(await screen.findByText(/consider a bigger plan\. This is a suggestion/)).toBeInTheDocument();
    expect(screen.getByText("Suggestion, not a measurement")).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/\$\d/);
  });
});

describe("count my usage toward my team", () => {
  it("is off until switched on, says totals only, and sends the choice", async () => {
    const mine = { team_id: "t-eng", team_name: "Engineering", share_usage: false, projects: [{ project_id: "mine", name: "My experiments", counted: false }] };
    const calls = mount("/count", { [`${base}/me/team`]: mine, [`${base}/me/projects/mine/team-count`]: { ...mine, share_usage: true } });
    const box = await screen.findByRole("switch", { name: "Count My experiments toward Engineering" });
    expect(box).not.toBeChecked();
    expect(screen.getByText(/never see your usage on its own/)).toBeInTheDocument();
    expect(screen.getByTestId("count-status")).toHaveTextContent("None of your projects count toward Engineering yet.");
    expect(screen.getByRole("switch", { name: "Count My experiments toward Engineering" })).toHaveTextContent("Count my usage");
    await userEvent.click(box);
    await waitFor(() => expect(calls.some((c) => c.startsWith("PUT") && c.endsWith("/me/projects/mine/team-count"))).toBe(true));
  });
  it("tells someone without a team to ask an admin", async () => {
    mount("/count", { [`${base}/me/team`]: { team_id: null, team_name: null, share_usage: false, projects: [] } });
    expect(await screen.findByText(/not in a team yet/)).toBeInTheDocument();
  });
});
