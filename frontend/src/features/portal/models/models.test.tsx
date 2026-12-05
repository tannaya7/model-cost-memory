import { afterAll, afterEach, beforeAll, describe, expect, it } from "vitest";
import { configure, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { setupServer } from "msw/node";
import { portalHandlers } from "../../../mocks/portal";
import type { PortalRole } from "../api/types";
import { PortalContext } from "../shell/context";
import { averageMix, savingIn } from "./derive";
import { ModelsScreen } from "./ModelsScreen";

configure({ asyncUtilTimeout: 8000 });
const server = setupServer(...portalHandlers);
beforeAll(() => server.listen());
afterEach(() => server.resetHandlers());
afterAll(() => server.close());

function renderModels(orgId = "northwind", role: PortalRole = "admin") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const ctx = { orgId, orgName: "Northwind Labs", base: `/company/${orgId}`, role, demo: false };
  return render(
    <QueryClientProvider client={client}>
      <PortalContext.Provider value={ctx}>
        <MemoryRouter initialEntries={[`/company/${orgId}/models`]}>
          <Routes>
            <Route path="/company/:orgId/models" element={<ModelsScreen />} />
            <Route path="/company/:orgId/me" element={<p>setup page</p>} />
          </Routes>
        </MemoryRouter>
      </PortalContext.Provider>
    </QueryClientProvider>,
  );
}

describe("Models: the mix", () => {
  it("shows who it is for, and one row per group with its models as percents in words", async () => {
    renderModels();
    expect(screen.getByRole("status")).toHaveTextContent("Loading your numbers.");
    const table = await screen.findByTestId("mix-table");
    expect(document.querySelector("[data-subtitle='models']")).toHaveTextContent(/^For admins: see which AI models/);
    const product = within(table).getByText("Product", { selector: "h3" }).closest("li") as HTMLElement;
    expect(product).toHaveTextContent("claude-opus-5-5 60%");
    expect(product).toHaveTextContent("claude-sonnet-5-5 30%");
    expect(within(product).getByText("A smaller model may do")).toBeInTheDocument();
    const sales = within(table).getByText("Sales", { selector: "h3" }).closest("li") as HTMLElement;
    expect(within(sales).getByText("Already well matched")).toBeInTheDocument();
    expect(within(product).getByRole("link", { name: "See details of claude-opus-5-5" })).toHaveAttribute("href", "/models");
  });

  it("switches from share of calls to share of money and says what each includes", async () => {
    renderModels();
    await screen.findByTestId("mix-table");
    expect(screen.getByText("Share of AI calls.")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("tab", { name: "By spend" }));
    expect(screen.getByText("Share of money at list price, not an invoice.")).toBeInTheDocument();
    const product = screen.getByText("Product", { selector: "h3" }).closest("li") as HTMLElement;
    expect(product).toHaveTextContent("claude-opus-5-5 80%");
  });

  it("draws the across-groups chart with its sentence, a hint and a table twin", async () => {
    renderModels();
    const chart = await screen.findByText("Across the groups shown").then((e) => e.closest("figure") as HTMLElement);
    expect(chart).toHaveTextContent("Hidden groups are not included.");
    expect(within(chart).getByRole("button", { name: "What does this mean? Across the groups shown" })).toBeInTheDocument();
    await userEvent.click(within(chart).getByRole("button", { name: "Show as a table" }));
    expect(within(chart).getByRole("table")).toBeInTheDocument();
    expect(within(chart).queryByText("Finance")).not.toBeInTheDocument();
  });

  it("shows a hidden group with the shared component and no numbers", async () => {
    renderModels();
    const table = await screen.findByTestId("mix-table");
    const hidden = table.querySelector("[data-hidden-row]") as HTMLElement;
    expect(within(hidden).getByText("Hidden for privacy")).toBeInTheDocument();
    expect(within(hidden).getByText("Hidden to protect privacy: fewer than 5 people.")).toBeInTheDocument();
    expect(hidden.textContent).not.toMatch(/\d%/);
  });
});

describe("Models: nudge cards", () => {
  it("shows up to three cards, biggest saving first, with the saving, the facts and the proof", async () => {
    renderModels();
    const nudges = await screen.findByTestId("nudges");
    const cards = Array.from(nudges.querySelectorAll("article")) as HTMLElement[];
    expect(cards.map((c) => c.getAttribute("data-nudge"))).toEqual(["Product", "Engineering", "Design"]);
    const product = cards[0];
    expect(within(product).getByText("Product: a smaller model may do")).toBeInTheDocument();
    expect(within(product).getByText("Saves about $410 a month")).toBeInTheDocument();
    expect(product).toHaveTextContent("short writing jobs (under 800 words, no tool use)");
    expect(product).not.toHaveTextContent("Saves about $410 a month.");
    expect(within(product).getByRole("link", { name: "Try it first" })).toHaveAttribute("href", "/retest");
    expect(within(product).getByRole("link", { name: "See details of claude-opus-5-5" })).toBeInTheDocument();
    await userEvent.click(within(product).getByRole("button", { name: "See how we know" }));
    expect(within(product).getByText(/a hint from how big and how long calls are/)).toBeInTheDocument();
    for (const name of ["Saves about $410 a month, Product", "See how we know, Product", "Try it first, Product"]) expect(within(product).getByRole("button", { name: `What does this mean? ${name}` })).toBeInTheDocument();
  });

  it("does not offer a trial to a viewer", async () => {
    renderModels("northwind", "viewer");
    const nudges = await screen.findByTestId("nudges");
    expect(within(nudges).queryByRole("link", { name: "Try it first" })).not.toBeInTheDocument();
  });

  it("parses the saving out of a nudge and averages only the groups that show", () => {
    expect(savingIn("Short jobs. Saves about $1,410 a month.")).toEqual({ usd: 1410, text: "Short jobs." });
    expect(savingIn("No figure here.").usd).toBeNull();
    const avg = averageMix(
      [
        { group_id: "a", group_name: "A", status: "shown", models: [{ model: "x", share_of_calls: 0.5, share_of_cost: 0.5 }], nudge: null },
        { group_id: "b", group_name: "B", status: "shown", models: [{ model: "x", share_of_calls: 1, share_of_cost: 1 }], nudge: null },
        { group_id: "c", group_name: "C", status: "hidden_few", models: [], nudge: null },
      ],
      "calls",
    );
    expect(avg[0].share_of_calls).toBeCloseTo(0.75);
  });
});

describe("Models: states and roles", () => {
  it("lets a manager see it and an employee not", async () => {
    const first = renderModels("northwind", "manager");
    expect(await screen.findByTestId("mix-table")).toBeInTheDocument();
    first.unmount();
    renderModels("northwind", "employee");
    expect(await screen.findByText("You cannot open this page")).toBeInTheDocument();
  });

  it("says why it is empty and what to do next", async () => {
    renderModels("empty");
    expect(await screen.findByText("No AI calls yet")).toBeInTheDocument();
    expect(screen.getByText("Once your team runs the setup line, the models they use show up here within a minute.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Show the setup line" })).toHaveAttribute("href", "/company/empty/me");
  });

  it("says nothing was lost on an error, and shows a refusal as not allowed", async () => {
    const first = renderModels("error");
    expect(await screen.findByRole("alert")).toHaveTextContent("We could not load this.");
    first.unmount();
    renderModels("forbidden");
    await waitFor(() => expect(screen.getByText("You cannot open this page")).toBeInTheDocument());
  });

  it("states the basis and that it is group level only", async () => {
    renderModels();
    await screen.findByTestId("mix-table");
    expect(screen.getByText(/Based on call size and type only\. Never on what people wrote\. Group level only\. Never one person\./)).toBeInTheDocument();
  });

  it("keeps the phone layout: rows become cards with labelled cells, nothing fixed wide", async () => {
    renderModels();
    const table = await screen.findByTestId("mix-table");
    expect(table.innerHTML).toContain("md:grid");
    expect(table.innerHTML).toContain("md:hidden");
    expect(table.innerHTML).not.toMatch(/(?:min-w|w)-\[\d{3,}px\]/);
  });
});
