import { afterEach, describe, expect, it, vi } from "vitest";
import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderWithProviders } from "../../test/render";
import { WithProject } from "../../app/project";
import { GettingStarted, stepsFor } from "./GettingStarted";

afterEach(() => { vi.unstubAllGlobals(); try { window.localStorage.clear(); } catch { /* ignore */ } });
const json = (b: unknown, status = 200) => new Response(JSON.stringify(b), { status, headers: { "content-type": "application/json" } });
const p = (path: string) => `/p/shop${path}`;
const base = { p, callsSeen: true, unnamedGroups: 0, jobCount: 2, hasAutomaticCheck: true, hasLimit: true, hasAlertAddress: true, hasPlanLimit: true, billing: "per_use" as const };

describe("the steps", () => {
  it("tick themselves from what is already true", () => {
    const s = stepsFor(base);
    expect(s.map((x) => x.id)).toEqual(["name", "check", "limit", "alerts"]);
    expect(s.every((x) => x.done)).toBe(true);
  });
  it("asks for a name while groups are waiting, a check when none is chosen, a limit, and an alert address", () => {
    const s = stepsFor({ ...base, unnamedGroups: 3, hasAutomaticCheck: false, hasLimit: false, hasAlertAddress: false, firstJob: "read-invoices" });
    expect(s.map((x) => [x.id, x.done])).toEqual([["name", false], ["check", false], ["limit", false], ["alerts", false]]);
    expect(s[0].title).toBe("Name your groups of calls");
    expect(s[1].to).toBe("/p/shop/jobs/read-invoices");
    expect(s[3].why).toMatch(/Slack|stuck in a loop/);
    expect(s[3].to).toBe("/p/shop/settings#alerts");
  });
  it("for a flat plan: no money limit and no answer check, but the plan's weekly allowance", () => {
    const flat = stepsFor({ ...base, billing: "subscription", hasPlanLimit: false });
    expect(flat.map((x) => x.id)).toEqual(["name", "plan-limit", "alerts"]);
    expect(flat[1].title).toBe("Tell us your plan's weekly allowance");
    expect(flat[1].to).toBe("/p/shop/settings#limits");
    expect(flat[1].done).toBe(false);
  });
  it("for a project that pays both ways, asks for both the money limit and the plan allowance", () => {
    expect(stepsFor({ ...base, billing: "both" }).map((x) => x.id)).toEqual(["name", "check", "limit", "plan-limit", "alerts"]);
  });
});

describe("the panel", () => {
  function mount(detail: object, jobs: object[], groups: object[] = []) {
    vi.stubGlobal("fetch", vi.fn(async (url: string) => {
      if (url.startsWith("/v1/jobs")) return json(jobs);
      if (url.startsWith("/v1/groups")) return json({ items: groups });
      if (url.startsWith("/v1/limits")) return json([]);
      if (url.startsWith("/v1/projects/p1")) return json({ project_id: "p1", billing_mode: "per_use", ...detail });
      return json([]);
    }));
    renderWithProviders(<WithProject id="p1" slug="shop"><GettingStarted /></WithProject>);
  }
  const job = { name: "a", run_count: 5, check_kind: "LATE_LABEL" };

  it("shows what is left, with why and a link, and can be hidden for good", async () => {
    mount({ monthly_budget_usd: null, webhook_url: null }, [job]);
    expect(await screen.findByText("Getting started")).toBeInTheDocument();
    expect(screen.getByText(/1 of 4 done|0 of 4 done/)).toBeInTheDocument();
    expect(screen.getByText(/stuck in a loop/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Add an alert address/ })).toHaveAttribute("href", "/p/shop/settings#alerts");
    await userEvent.click(screen.getByRole("button", { name: "Hide this" }));
    await waitFor(() => expect(screen.queryByTestId("getting-started")).toBeNull());
    expect(window.localStorage.getItem("mcm:getting-started:hidden:p1")).toBe("1");
  });
  it("is not shown before the first call, and not when everything is done", async () => {
    mount({ monthly_budget_usd: null, webhook_url: null }, [{ ...job, run_count: 0 }]);
    await new Promise((r) => setTimeout(r, 50));
    expect(screen.queryByTestId("getting-started")).toBeNull();
  });
  it("disappears by itself once every step is done", async () => {
    mount({ monthly_budget_usd: 400, webhook_url: "https://hooks.example/x" }, [{ ...job, check_kind: "ANSWER_KEY" }]);
    await new Promise((r) => setTimeout(r, 80));
    expect(screen.queryByTestId("getting-started")).toBeNull();
  });
});
