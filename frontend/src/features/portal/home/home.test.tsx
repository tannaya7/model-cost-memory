import { afterAll, afterEach, beforeAll, describe, expect, it } from "vitest";
import { screen, waitFor, within } from "@testing-library/react";
import { render } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { setupServer } from "msw/node";
import { http, HttpResponse } from "msw";
import { portalHandlers } from "../../../mocks/portal";
import type { PortalRole } from "../api/types";
import { PortalContext } from "../shell/context";
import { HomeScreen } from "./HomeScreen";
import { toWeeks } from "./SpendOverTime";
import { buildSeries } from "../../../mocks/portal/home";

const server = setupServer(...portalHandlers);
beforeAll(() => server.listen());
afterEach(() => {
  server.resetHandlers();
  Object.defineProperty(window, "innerWidth", { value: 1024, configurable: true });
});
afterAll(() => server.close());

function renderHome(orgId = "northwind", role: PortalRole = "admin", search = "") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const ctx = { orgId, orgName: "Northwind Labs", base: `/company/${orgId}`, role, demo: false };
  return render(
    <QueryClientProvider client={client}>
      <PortalContext.Provider value={ctx}>
        <MemoryRouter initialEntries={[`/company/${orgId}/home${search}`]}>
          <Routes>
            <Route path="/company/:orgId/home" element={<HomeScreen />} />
            <Route path="/company/:orgId/me" element={<p>your own view page</p>} />
          </Routes>
        </MemoryRouter>
      </PortalContext.Provider>
    </QueryClientProvider>,
  );
}

describe("Home: the numbers shown", () => {
  it("shows the four tiles with their units, the saving range and the part that depends on use we cannot see", async () => {
    renderHome();
    expect(screen.getByRole("status")).toHaveTextContent("Loading your numbers.");
    const tiles = await screen.findByTestId("home-tiles");
    expect(within(tiles).getByRole("heading", { name: "We spent" })).toBeInTheDocument();
    expect(within(tiles).getAllByText("at list price, not an invoice").length).toBe(1);
    expect(within(tiles).getByText("up 12%")).toBeInTheDocument();
    expect(within(tiles).getByText("$920 to $1,480 a month")).toBeInTheDocument();
    expect(within(tiles).getByText("Suggestions, not a promise.")).toBeInTheDocument();
    expect(within(tiles).getByText("Of this, up to $310 depends on use we cannot see.")).toBeInTheDocument();
    expect(within(tiles).getByText("94% got a price")).toBeInTheDocument();
    expect(within(tiles).getByRole("link", { name: "See how we worked this out" })).toHaveAttribute("href", "/company/northwind/advisor");
    // Every tile has a hint button.
    for (const name of ["We spent", "Compared to last month", "We could save", "AI calls"]) expect(within(tiles).getByRole("button", { name: `What does this mean? ${name}` })).toBeInTheDocument();
  });

  it("shows who the page is for, under the title", async () => {
    renderHome();
    await screen.findByTestId("home-tiles");
    expect(screen.getByRole("heading", { level: 1, name: "Northwind Labs" })).toBeInTheDocument();
    expect(screen.getByText("For owners and admins: how much your company spends on AI, and what to do next.")).toBeInTheDocument();
  });

  it("lists the biggest groups, opens one in the company layout, and hides a small group without any figure", async () => {
    renderHome();
    const panel = await screen.findByRole("region", { name: "Biggest groups" });
    expect(within(panel).getByRole("link", { name: "Open Engineering in the company layout" })).toHaveAttribute("href", "/company/northwind/tree?node=g-eng");
    const hidden = panel.querySelector("[data-hidden-group='Design']") as HTMLElement;
    expect(hidden).toHaveTextContent("Hidden for privacy");
    expect(hidden).toHaveTextContent("Hidden to protect privacy: fewer than 5 people.");
    expect(hidden.textContent).not.toMatch(/\$|%/);
    expect(within(panel).queryByText("Smaller groups")).toBeNull();
  });

  it("shows up to three next steps, each with a button that says what it does, and the alerts", async () => {
    renderHome();
    const next = await screen.findByRole("region", { name: "What to do next" });
    expect(within(next).getAllByRole("listitem")).toHaveLength(3);
    expect(within(next).getByRole("link", { name: "Open the plan advisor" })).toHaveAttribute("href", "/company/northwind/advisor");
    expect(within(next).getByRole("link", { name: "Set a monthly cap" })).toBeInTheDocument();
    const alerts = screen.getByRole("region", { name: "Alerts" });
    expect(within(alerts).getByText("3 open")).toBeInTheDocument();
    expect(within(alerts).getByText("Support used 87% of its weekly limit.")).toBeInTheDocument();
    expect(within(alerts).getByRole("link", { name: "See all alerts" })).toHaveAttribute("href", "/company/northwind/alerts");
  });

  it("has a table twin for the chart and a legend that hides a group", async () => {
    const user = userEvent.setup();
    renderHome();
    const chart = await screen.findByText("Spend over time");
    expect(chart).toBeInTheDocument();
    expect(screen.getByText("Each bar is one day or week. Taller means more spend. Colours are groups.")).toBeInTheDocument();
    const legend = screen.getByRole("list", { name: "Groups shown in the chart" });
    const eng = within(legend).getByRole("button", { name: "Engineering" });
    expect(eng).toHaveAttribute("aria-pressed", "true");
    await user.click(eng);
    expect(eng).toHaveAttribute("aria-pressed", "false");
    await user.click(screen.getByRole("button", { name: "Show as a table" }));
    const table = screen.getByRole("table");
    expect(within(table).getByRole("columnheader", { name: "Total" })).toBeInTheDocument();
    expect(within(table).getByRole("columnheader", { name: "Day" })).toBeInTheDocument();
  });

  it("asks for the period that was picked", async () => {
    const user = userEvent.setup();
    const asked: string[] = [];
    server.events.on("request:start", ({ request }) => {
      if (request.url.includes("/home")) asked.push(new URL(request.url).searchParams.get("period") ?? "");
    });
    renderHome();
    await screen.findByTestId("home-tiles");
    await user.click(screen.getByRole("tab", { name: "7 days" }));
    await waitFor(() => expect(asked).toContain("7d"));
    expect(asked[0]).toBe("30d");
    server.events.removeAllListeners();
  });
});

describe("Home: roles", () => {
  it("a viewer reads the numbers but gets no next steps and no download", async () => {
    renderHome("northwind", "viewer");
    await screen.findByTestId("home-tiles");
    expect(screen.getByText("For finance and leaders: company numbers to read. You cannot change anything here.")).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "What to do next" })).toBeNull();
    expect(screen.queryByRole("link", { name: "Download spreadsheet" })).toBeNull();
  });

  it("an admin can download", async () => {
    renderHome();
    expect(await screen.findByRole("link", { name: "Download spreadsheet" })).toHaveAttribute("href", "/company/northwind/exports");
  });

  it("a manager sees their own subtitle and no advisor button", async () => {
    renderHome("northwind", "manager");
    await screen.findByTestId("home-tiles");
    expect(screen.getByText("For managers: your group and the groups inside it, nothing else.")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "See how we worked this out" })).toBeNull();
  });

  it("an employee goes to their own view", async () => {
    renderHome("northwind", "employee");
    expect(await screen.findByText("your own view page")).toBeInTheDocument();
  });
});

describe("Home: the other states", () => {
  it("empty: says why and offers the setup line", async () => {
    renderHome("empty");
    expect(await screen.findByText("No AI calls yet")).toBeInTheDocument();
    expect(screen.getByText("Once your team runs the setup line, numbers show up here within a minute.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Show the setup line" })).toHaveAttribute("href", "/company/empty/me");
    expect(screen.queryByTestId("home-tiles")).toBeNull();
  });

  it("error: nothing was lost, and a button tries again", async () => {
    const user = userEvent.setup();
    renderHome("error");
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("We could not load this.");
    expect(alert).toHaveTextContent("Nothing was lost.");
    server.use(http.get("*/v1/organisations/:org/home", () => HttpResponse.json((server.listHandlers(), {}), { status: 500 })));
    await user.click(within(alert).getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    // The header stays: a failed panel never blanks the page.
    expect(screen.getByRole("heading", { level: 1 })).toBeInTheDocument();
  });

  it("not allowed: says so in plain words and points to the person's own page", async () => {
    renderHome("forbidden");
    expect(await screen.findByText("You cannot open this page")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Go to your own view" })).toHaveAttribute("href", "/company/forbidden/me");
  });

  it("partial: names the groups that have not started", async () => {
    server.use(
      http.get("*/v1/organisations/:org/home", async ({ request }) => {
        const real = await (await fetch(new Request(request.url.replace(/.*\/v1/, "http://x/v1"), { method: "GET" })).catch(() => null))?.json?.().catch(() => null);
        return HttpResponse.json({ ...(real ?? {}) });
      }),
    );
    // Simple path: build the answer directly.
    const { buildHome } = await import("../../../mocks/portal/home");
    server.use(http.get("*/v1/organisations/:org/home", () => HttpResponse.json({ ...buildHome("northwind", "30d"), not_started_groups: ["Design", "Sales"] })));
    renderHome();
    expect(await screen.findByText("Design and Sales have not made a call yet.")).toBeInTheDocument();
  });
});

describe("Home on a phone (390 px wide)", () => {
  it("joins days into weeks so the bars stay readable", () => {
    const days = buildSeries("30d");
    const weeks = toWeeks(days);
    expect(weeks.granularity).toBe("week");
    expect(weeks.points.length).toBe(Math.ceil(days.points.length / 7));
    const sum = (s: typeof days) => s.points.reduce((a, p) => a + Object.values(p.values).reduce((x, y) => x + y, 0), 0);
    expect(Math.round(sum(weeks))).toBe(Math.round(sum(days)));
  });

  it("draws the chart by week when the window is narrow, and nothing is a fixed width wider than the screen", async () => {
    Object.defineProperty(window, "innerWidth", { value: 390, configurable: true });
    const user = userEvent.setup();
    renderHome();
    await screen.findByTestId("home-tiles");
    await user.click(screen.getByRole("button", { name: "Show as a table" }));
    expect(screen.getByRole("columnheader", { name: "Week" })).toBeInTheDocument();
    for (const el of Array.from(document.querySelectorAll<HTMLElement>("[style]"))) {
      const w = parseFloat(el.style.width || "0");
      if (el.style.width.endsWith("px")) expect(w, el.outerHTML.slice(0, 80)).toBeLessThanOrEqual(390);
    }
    // The wide parts scroll inside themselves, never the page.
    expect(screen.getByTestId("period-scroll")).toHaveClass("overflow-x-auto");
    expect(document.querySelector("[data-screen='home']")).toHaveClass("min-w-0");
  });
});
