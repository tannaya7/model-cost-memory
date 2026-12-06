import { afterAll, afterEach, beforeAll, describe, expect, it } from "vitest";
import { configure, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { setupServer } from "msw/node";
import { portalHandlers } from "../../../mocks/portal";
import type { PortalRole } from "../api/types";
import { PortalContext } from "../shell/context";
import { BreakdownScreen } from "./BreakdownScreen";
import { niceMax } from "./StackedChart";

configure({ asyncUtilTimeout: 8000 });
const server = setupServer(...portalHandlers);
beforeAll(() => server.listen());
afterEach(() => {
  server.resetHandlers();
  Object.defineProperty(window, "innerWidth", { value: 1024, configurable: true });
});
afterAll(() => server.close());

function renderIt(opts: { org?: string; role?: PortalRole; search?: string } = {}) {
  const { org = "northwind", role = "admin", search = "" } = opts;
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const ctx = { orgId: org, orgName: "Northwind Labs", base: `/company/${org}`, role, demo: false };
  return render(
    <QueryClientProvider client={client}>
      <PortalContext.Provider value={ctx}>
        <MemoryRouter initialEntries={[`/company/${org}/breakdown${search}`]}>
          <Routes>
            <Route path="/company/:orgId/breakdown" element={<BreakdownScreen />} />
          </Routes>
        </MemoryRouter>
      </PortalContext.Provider>
    </QueryClientProvider>,
  );
}

describe("Breakdown: the numbers", () => {
  it("loads, then shows the title, who it is for, the controls and a hint on each", async () => {
    renderIt({ search: "?by=department" });
    expect(screen.getByRole("status", { name: "Loading your numbers." })).toBeInTheDocument();
    expect(await screen.findByRole("table", {}, { timeout: 3000 })).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 1, name: "Breakdown" })).toBeInTheDocument();
    expect(screen.getByText("For admins and viewers: compare groups, roles or AI accounts side by side over time.")).toBeInTheDocument();
    for (const name of ["Compare by", "Show", "Level", "Period"]) expect(screen.getByRole("button", { name: `What does this mean? ${name}` })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Department", selected: true })).toBeInTheDocument();
  });

  it("lists shown rows with spend, share, calls and tokens, and a hidden row with the plain words and no figure", async () => {
    renderIt({ search: "?by=department" });
    const table = await screen.findByRole("table");
    const eng = within(table).getByRole("link", { name: "Open Engineering in the company layout" });
    expect(eng).toHaveAttribute("href", "/company/northwind/tree?node=g-eng");
    const row = eng.closest("tr") as HTMLElement;
    expect(row.textContent).toMatch(/\$[\d,]+/);
    expect(row.textContent).toMatch(/\d+%/);
    const hidden = table.querySelector("[data-hidden-group='Design']") as HTMLElement;
    expect(hidden).toHaveTextContent("Hidden for privacy");
    expect(hidden).toHaveTextContent("Hidden to protect privacy: fewer than 5 people.");
    expect(hidden.textContent).not.toMatch(/\$|%/);
  });

  it("says what the total covers and does not claim it is the company total", async () => {
    renderIt({ search: "?by=department" });
    const total = await screen.findByText("Total of the rows shown");
    const box = total.closest("[data-part='total']") as HTMLElement;
    expect(box).toHaveTextContent("at list price, not an invoice");
    expect(box).toHaveTextContent("Hidden groups are not in this total. The company total on Home includes them.");
    expect(within(box).getByRole("button", { name: "What does this mean? Total of the rows shown" })).toBeInTheDocument();
  });

  it("small teams are added together in one row", async () => {
    renderIt({ search: "?by=team" });
    const table = await screen.findByRole("table");
    expect(within(table).getByText("Smaller groups")).toBeInTheDocument();
    expect(within(table).getByText("added together")).toBeInTheDocument();
  });

  it("has a chart with a sentence, a legend that hides a group, and a table twin", async () => {
    const user = userEvent.setup();
    renderIt({ search: "?by=department" });
    await screen.findByRole("table");
    expect(screen.getByText("Each bar is one week or day. Taller means more. Colours are groups. Bars start at zero.")).toBeInTheDocument();
    const legend = screen.getByRole("list", { name: "Groups shown in the chart" });
    const eng = within(legend).getByRole("button", { name: "Engineering" });
    expect(eng).toHaveAttribute("aria-pressed", "true");
    await user.click(eng);
    expect(eng).toHaveAttribute("aria-pressed", "false");
    expect(screen.getByRole("img")).toHaveAttribute("aria-label", "Spend per group over time.");
    await user.click(screen.getByRole("button", { name: "Show as a table" }));
    expect(screen.getAllByRole("table").length).toBe(2);
  });

  it("the scale starts at zero and ends on a round number", () => {
    expect(niceMax(0)).toBe(1);
    expect(niceMax(730)).toBe(1000);
    expect(niceMax(1900)).toBe(2000);
    expect(niceMax(3100)).toBe(5000);
  });

  it("asks for what was picked: compare by, measure, level and period", async () => {
    const user = userEvent.setup();
    const asked: URL[] = [];
    server.events.on("request:start", ({ request }) => {
      if (request.url.includes("/breakdown")) asked.push(new URL(request.url));
    });
    renderIt({ search: "?by=department" });
    await screen.findByRole("table");
    await user.selectOptions(screen.getByLabelText("Show"), "Calls");
    await waitFor(() => expect(asked.some((u) => u.searchParams.get("metric") === "calls")).toBe(true));
    await user.selectOptions(screen.getByLabelText("Level"), "Second layer");
    await waitFor(() => expect(asked.some((u) => u.searchParams.get("level") === "2")).toBe(true));
    await user.click(screen.getByRole("tab", { name: "7 days" }));
    await waitFor(() => expect(asked.some((u) => u.searchParams.get("period") === "7d")).toBe(true));
    await user.click(screen.getByRole("tab", { name: "Role" }));
    await waitFor(() => expect(asked.some((u) => u.searchParams.get("by") === "role")).toBe(true));
    expect(screen.queryByLabelText("Level")).toBeNull();
    server.events.removeAllListeners();
  });

  it("by role: Writer is hidden by name only; by account: a row opens a drawer with totals and no people", async () => {
    const user = userEvent.setup();
    renderIt({ search: "?by=role" });
    const table = await screen.findByRole("table");
    expect(table.querySelector("[data-hidden-group='Writer']")).toBeTruthy();
    expect(screen.getByText(/Roles are counted across the whole company/)).toBeInTheDocument();
    await user.click(screen.getByRole("tab", { name: "Account" }));
    await user.click(await screen.findByRole("button", { name: "Open Claude Max team seats" }));
    const drawer = screen.getByRole("dialog", { name: "Account: Claude Max team seats" });
    expect(drawer).toHaveTextContent("Only totals, never people.");
    // The line shows in the table and again in its chart words, so more than one match is right.
    expect(screen.getAllByText("Not linked to an account").length).toBeGreaterThan(0);
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).toBeNull();
  });
});

describe("Breakdown: states and roles", () => {
  it("empty: says there are no calls and offers 90 days", async () => {
    renderIt({ org: "empty" });
    expect(await screen.findByText("No AI calls in this period.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Try 90 days" })).toBeInTheDocument();
  });

  it("everything hidden: says so and points to the company total", async () => {
    renderIt({ org: "allhidden" });
    expect(await screen.findByText("Every group here has fewer than 5 people, so nothing can be shown.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "See the whole company" })).toHaveAttribute("href", expect.stringContaining("/company/allhidden/home"));
    expect(screen.queryByRole("table")).toBeNull();
    expect(document.querySelector("[data-state='all-hidden']")?.textContent).not.toMatch(/\$|%/);
  });

  it("error and refusal", async () => {
    const a = renderIt({ org: "error" });
    expect(await screen.findByText("We could not load this.")).toBeInTheDocument();
    a.unmount();
    renderIt({ org: "forbidden" });
    expect(await screen.findByText("You cannot open this page")).toBeInTheDocument();
  });

  it("an admin can download; a viewer and a manager cannot", async () => {
    const a = renderIt({ search: "?by=department" });
    await screen.findByRole("table");
    expect(screen.getByRole("button", { name: "Download spreadsheet" })).toBeInTheDocument();
    a.unmount();
    const b = renderIt({ role: "viewer", search: "?by=department" });
    await screen.findByRole("table");
    expect(screen.queryByRole("button", { name: "Download spreadsheet" })).toBeNull();
    b.unmount();
    renderIt({ role: "manager", search: "?by=department" });
    await screen.findByRole("table");
    expect(screen.queryByRole("button", { name: "Download spreadsheet" })).toBeNull();
  });

  it("an employee is not allowed", async () => {
    renderIt({ role: "employee" });
    expect(await screen.findByText("You cannot open this page")).toBeInTheDocument();
  });

  it("on a phone (390px) the table becomes cards, with a sort choice", async () => {
    Object.defineProperty(window, "innerWidth", { value: 390, configurable: true });
    renderIt({ search: "?by=department" });
    await waitFor(() => expect(document.querySelector("[data-part='cards']")).toBeTruthy());
    expect(screen.queryByRole("table")).toBeNull();
    expect(screen.getByLabelText("Sort by")).toBeInTheDocument();
    expect(document.querySelector("[data-screen='breakdown']")?.className).toContain("min-w-0");
    expect(document.querySelector("[data-hidden-group='Design']")).toBeTruthy();
  });
});
