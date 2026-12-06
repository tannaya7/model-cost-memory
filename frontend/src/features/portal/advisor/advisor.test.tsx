import { afterAll, afterEach, beforeAll, describe, expect, it } from "vitest";
import { configure, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { setupServer } from "msw/node";
import { portalHandlers } from "../../../mocks/portal";
import { resetAdvisorMock } from "../../../mocks/portal/advisor";
import type { PortalRole } from "../api/types";
import { savingWords, money } from "./derive";
import { PortalContext } from "../shell/context";
import { AdvisorScreen } from "./AdvisorScreen";
import { watchDemoWrites } from "../testing/render3d";

configure({ asyncUtilTimeout: 8000 });
const server = setupServer(...portalHandlers);
beforeAll(() => server.listen());
afterEach(() => { server.resetHandlers(); resetAdvisorMock(); });
afterAll(() => server.close());

function renderAdvisor(orgId = "northwind", role: PortalRole = "admin", demo = false) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const ctx = { orgId, orgName: "Northwind Labs", base: `/company/${orgId}`, role, demo };
  return render(
    <QueryClientProvider client={client}>
      <PortalContext.Provider value={ctx}>
        <MemoryRouter initialEntries={[`/company/${orgId}/advisor`]}>
          <Routes>
            <Route path="/company/:orgId/advisor" element={<AdvisorScreen />} />
          </Routes>
        </MemoryRouter>
      </PortalContext.Provider>
    </QueryClientProvider>,
  );
}
const row = (name: string) => screen.findByText(name, { selector: "h3" }).then((h) => h.closest("li") as HTMLElement);

describe("Plan advisor: the numbers", () => {
  it("shows who it is for, the roll-up headline as a range, and what depends on use we cannot see", async () => {
    renderAdvisor();
    expect(screen.getByRole("status")).toHaveTextContent("Loading your numbers.");
    const head = await screen.findByTestId("advisor-headline");
    expect(head).toHaveTextContent("If you follow all of these: about $2,277 less a month, between $1,900 and $2,500. This is an estimate.");
    expect(head).toHaveTextContent("Of which about $1,440 depends on use we cannot see.");
    expect(document.querySelector("[data-subtitle='advisor']")).toHaveTextContent(/^For admins and finance/);
  });

  it("shows today, if you switch and you would save, each with what it includes and a hint, and a range for the saving", async () => {
    renderAdvisor();
    const sum = await screen.findByTestId("advisor-summary");
    expect(within(sum).getByText("$4,637 a month")).toBeInTheDocument();
    expect(within(sum).getByText("$2,360 a month")).toBeInTheDocument();
    expect(within(sum).getByText("$2,277 a month")).toBeInTheDocument();
    expect(sum).toHaveTextContent("Between $1,900 and $2,500 a month.");
    expect(within(sum).getAllByText(/Hidden groups and plans without a price are not included/)).toHaveLength(2);
    for (const n of ["Today", "If you switch", "You would save"]) expect(within(sum).getByRole("button", { name: `What does this mean? ${n}` })).toBeInTheDocument();
  });

  it("shows each group with its plan, advice, a confidence badge in words and a range, never one bare saving", async () => {
    renderAdvisor();
    const product = await row("Product");
    await waitFor(() => expect(within(product).getByText("Claude Max")).toBeInTheDocument());
    expect(within(product).getByText("12 seats")).toBeInTheDocument();
    expect(within(product).getByText(/^Saves about \$960 a month\./)).toHaveTextContent("Between $800 and $1,040.");
    expect(within(product).getByText("Confidence: Medium")).toBeInTheDocument();
    expect(within(product).getByText(/Pro is enough/)).toBeInTheDocument();
    // The growth what-if is its own line.
    expect(within(product).getByText(/If use grows 25%:/).closest("p")).toHaveTextContent("Pro still fits.");
    const eng = await row("Engineering");
    expect(within(eng).getByText(/If use grows 25%:/).closest("p")).toHaveTextContent("gets tight");
    expect(within(eng).getByText(/Saves about \$837 a month/)).toBeInTheDocument();
  });

  it("opens the numbers behind a piece of advice", async () => {
    renderAdvisor();
    const product = await row("Product");
    await userEvent.click(within(product).getByRole("button", { name: /^Show the numbers/ }));
    expect(within(product).getByText(/busiest week the average person used about 30 percent/)).toBeInTheDocument();
    expect(within(product).getByText(/the provider does not publish its limits/)).toBeInTheDocument();
  });

  it("says a plan with no checked price needs one, and lets the admin type it", async () => {
    renderAdvisor();
    const sales = await row("Sales");
    await waitFor(() => expect(within(sales).getByText("Type the price to see a number.")).toBeInTheDocument());
    const acc = await screen.findByTestId("accounts-editor");
    const card = within(acc).getByText("ChatGPT Business, Sales").closest("li") as HTMLElement;
    expect(within(card).getByText("We have not checked this price. Type what you pay.")).toBeInTheDocument();
    await userEvent.type(within(card).getByLabelText("Price each: ChatGPT Business, Sales"), "30");
    expect(within(card).getByText("Price source: typed by you")).toBeInTheDocument();
    await userEvent.click(within(card).getByRole("button", { name: "Save this account: ChatGPT Business, Sales" }));
    await within(card).findByText("Saved. Your real plan was not changed.");
    // Now the advisor knows the cost: 8 seats at $30.
    await waitFor(async () => expect(within(await row("Sales")).getByText("$240 a month")).toBeInTheDocument());
  });
});

describe("Plan advisor: trying plans", () => {
  it("changes the saving live when a plan is picked, with a range and a cheaper-plan warning", async () => {
    renderAdvisor();
    const product = await row("Product");
    await waitFor(() => expect(within(product).getByText("Claude Max")).toBeInTheDocument());
    expect(within(product).getByText("No change")).toBeInTheDocument();
    await userEvent.selectOptions(within(product).getByLabelText("Try this: Product"), "p-pro");
    const result = await waitFor(() => {
      const r = product.querySelector("[data-result='Product']") as HTMLElement;
      expect(r).toHaveTextContent("Saves about $960 a month.");
      return r;
    });
    expect(result).toHaveTextContent(/Between \$\d[\d,]* and \$[\d,]+\./);
    expect(result).toHaveTextContent("Check the provider's usage page before you move to a cheaper plan.");
    // The summary now says these are the person's own tries.
    await waitFor(() => expect(screen.getByTestId("advisor-summary")).toHaveAttribute("data-source", "tries"));
    // A pricier plan shows extra cost, not a saving.
    await userEvent.selectOptions(within(product).getByLabelText("Try this: Product"), "p-teamprem");
    await waitFor(() => expect(product.querySelector("[data-result='Product']")).toHaveTextContent(/Costs about \$300 more a month/));
  });

  it("will not guess a price for a plan we have not checked", async () => {
    renderAdvisor();
    const product = await row("Product");
    await waitFor(() => expect(within(product).getByText("Claude Max")).toBeInTheDocument());
    await userEvent.selectOptions(within(product).getByLabelText("Try this: Product"), "p-chatgpt");
    expect(within(product).getByText(/Type the price to see a number\./)).toBeInTheDocument();
    expect(within(product).getByRole("link", { name: "Type the price in Your accounts" })).toBeInTheDocument();
  });

  it("resets to today", async () => {
    renderAdvisor();
    const product = await row("Product");
    await waitFor(() => expect(within(product).getByText("Claude Max")).toBeInTheDocument());
    const reset = screen.getByRole("button", { name: "Reset to today" });
    expect(reset).toBeDisabled();
    await userEvent.selectOptions(within(product).getByLabelText("Try this: Product"), "p-pro");
    expect(reset).toBeEnabled();
    await userEvent.click(reset);
    expect(within(product).getByLabelText("Try this: Product")).toHaveValue("");
  });

  it("says in plain words that Apply only updates our records, and does so after confirming", async () => {
    renderAdvisor();
    const product = await row("Product");
    await waitFor(() => expect(within(product).getByText("Claude Max")).toBeInTheDocument());
    expect(screen.getByText("This only updates what you tell us you pay. To change a real plan, do it with your provider.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Apply" })).toBeDisabled();
    await userEvent.selectOptions(within(product).getByLabelText("Try this: Product"), "p-pro");
    await userEvent.click(screen.getByRole("button", { name: "Apply" }));
    const confirm = screen.getByRole("group", { name: "Update TokenHeron's records?" });
    expect(confirm).toHaveTextContent("It does NOT change your real plan with the provider.");
    await userEvent.click(within(confirm).getByRole("button", { name: "Update our records" }));
    const done = await screen.findByTestId("applied");
    expect(done).toHaveTextContent("Done. 1 group's record was updated. Your real plan was not changed.");
    // The records changed: Product is now on Pro, so its advice no longer suggests a move.
    await waitFor(async () => expect(within(await row("Product")).getByText(/^Keep Claude Pro\./)).toBeInTheDocument());
  });

  it("can be cancelled without changing anything", async () => {
    renderAdvisor();
    const product = await row("Product");
    await waitFor(() => expect(within(product).getByText("Claude Max")).toBeInTheDocument());
    await userEvent.selectOptions(within(product).getByLabelText("Try this: Product"), "p-pro");
    await userEvent.click(screen.getByRole("button", { name: "Apply" }));
    await userEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("group", { name: "Update TokenHeron's records?" })).not.toBeInTheDocument();
    expect(screen.queryByTestId("applied")).not.toBeInTheDocument();
  });
});

describe("Plan advisor: scenarios", () => {
  it("saves a scenario, lists it, loads it back and deletes it", async () => {
    renderAdvisor();
    const product = await row("Product");
    await waitFor(() => expect(within(product).getByText("Claude Max")).toBeInTheDocument());
    const panel = await screen.findByTestId("scenarios");
    await within(panel).findByText("No saved scenarios yet. Try some plans, then save them under a name.");
    await userEvent.click(within(panel).getByRole("button", { name: "Save as a scenario" }));
    expect(within(panel).getByText("Give it a name first.")).toBeInTheDocument();
    await userEvent.type(within(panel).getByLabelText("Name for this scenario"), "Q1 plan");
    await userEvent.click(within(panel).getByRole("button", { name: "Save as a scenario" }));
    expect(await within(panel).findByText("Pick a different plan for a group first.")).toBeInTheDocument();
    await userEvent.selectOptions(within(product).getByLabelText("Try this: Product"), "p-pro");
    await userEvent.click(within(panel).getByRole("button", { name: "Save as a scenario" }));
    await within(panel).findByText("Q1 plan", { selector: "span" });
    await userEvent.click(screen.getByRole("button", { name: "Reset to today" }));
    await userEvent.click(within(panel).getByRole("button", { name: "Load Q1 plan" }));
    expect(within(product).getByLabelText("Try this: Product")).toHaveValue("p-pro");
    await userEvent.click(within(panel).getByRole("button", { name: "Delete Q1 plan" }));
    await waitFor(() => expect(within(panel).queryByText("Q1 plan", { selector: "span" })).not.toBeInTheDocument());
  });
});

describe("Plan advisor: accounts and readings", () => {
  it("lists the accounts with the price source and its date", async () => {
    renderAdvisor();
    const acc = await screen.findByTestId("accounts-editor");
    const card = within(acc).getByText("Claude Max, Product").closest("li") as HTMLElement;
    expect(within(card).getByText("Covers Product.")).toBeInTheDocument();
    expect(within(card).getByLabelText("Seats: Claude Max, Product")).toHaveValue("12");
    expect(await within(card).findByText(/^Price source: list price, checked (Dec 2|2 Dec)$/)).toBeInTheDocument();
  });

  it("checks a reading before it is sent, then saves it", async () => {
    renderAdvisor();
    const form = await screen.findByTestId("readings");
    expect(within(form).getByText("What percent of the plan did this group use? Find it on your provider's usage page.")).toBeInTheDocument();
    await userEvent.click(within(form).getByRole("button", { name: "Save this reading" }));
    expect(within(form).getByRole("alert")).toHaveTextContent("Pick a group");
    await userEvent.selectOptions(within(form).getByLabelText("Group"), "g-product");
    await userEvent.type(within(form).getByLabelText("Percent used"), "140");
    await userEvent.click(within(form).getByRole("button", { name: "Save this reading" }));
    expect(within(form).getByRole("alert")).toHaveTextContent("Type a number from 0 to 100.");
    await userEvent.clear(within(form).getByLabelText("Percent used"));
    await userEvent.type(within(form).getByLabelText("Percent used"), "18");
    await userEvent.click(within(form).getByRole("button", { name: "Save this reading" }));
    expect(await within(form).findByRole("status")).toHaveTextContent("Saved.");
  });
});

describe("Plan advisor: hidden groups, roles and states", () => {
  it("explains a hidden group with the shared component and gives no advice, no number", async () => {
    renderAdvisor();
    const hidden = await screen.findByText("Finance", { selector: "span" }).then((s) => s.closest("li") as HTMLElement);
    expect(within(hidden).getByText("Hidden for privacy")).toBeInTheDocument();
    expect(within(hidden).getByText("Hidden to protect privacy: fewer than 5 people.")).toBeInTheDocument();
    expect(within(hidden).getByText("No advice for this group.")).toBeInTheDocument();
    expect(within(hidden).getByText(/Fewer than 5 people used AI here, so we give no advice\. You can still try plans\./)).toBeInTheDocument();
    const clone = hidden.cloneNode(true) as HTMLElement;
    clone.querySelectorAll("select").forEach((x) => x.remove());
    expect(clone.textContent).not.toMatch(/\$\d/);
    expect(within(hidden).queryByText(/Confidence/)).not.toBeInTheDocument();
  });

  it("lets a viewer try plans but not save, apply or edit", async () => {
    renderAdvisor("northwind", "viewer");
    const product = await row("Product");
    expect(screen.getByText("You can try plans but not save or apply them. Ask an owner or admin to do that.")).toBeInTheDocument();
    expect(within(product).getByLabelText("Try this: Product")).toBeEnabled();
    expect(screen.queryByRole("button", { name: "Apply" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Save as a scenario" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Add an account" })).not.toBeInTheDocument();
    expect(screen.queryByTestId("readings")).not.toBeInTheDocument();
  });

  it("opens READ ONLY for a manager: advice and the what-if stay, every write control is gone", async () => {
    renderAdvisor("northwind", "manager");
    const product = await row("Product");
    expect(screen.getByText("You can try plans but not save or apply them. Ask an owner or admin to do that.")).toBeInTheDocument();
    expect(within(product).getByLabelText("Try this: Product")).toBeEnabled();
    expect(screen.queryByRole("button", { name: "Apply" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Save as a scenario" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Add an account" })).not.toBeInTheDocument();
    expect(screen.queryByTestId("scenarios")).not.toBeInTheDocument();
    expect(screen.queryByTestId("readings")).not.toBeInTheDocument();
  });

  it("tells an employee the page is not for them", async () => {
    renderAdvisor("northwind", "employee");
    expect(await screen.findByText("You cannot open this page")).toBeInTheDocument();
    expect(screen.queryByTestId("advisor-summary")).not.toBeInTheDocument();
  });

  it("shows the empty state with a next step, and the accounts editor still works", async () => {
    renderAdvisor("empty");
    expect(await screen.findByText("Not enough calls to advise yet")).toBeInTheDocument();
    expect(screen.getByText(/We need a few weeks of calls before we can advise\./)).toBeInTheDocument();
    expect(await screen.findByTestId("accounts-editor")).toBeInTheDocument();
  });

  it("shows an error that says nothing was lost, and a refusal as not allowed", async () => {
    const first = renderAdvisor("error");
    expect(await screen.findByRole("alert")).toHaveTextContent("We could not load this.");
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
    first.unmount();
    renderAdvisor("forbidden");
    expect(await screen.findByText("You cannot open this page")).toBeInTheDocument();
  });
});

describe("Plan advisor: helpers and the phone layout", () => {
  it("writes savings and extra costs as words with a range", () => {
    expect(money(2277)).toBe("$2,277");
    expect(savingWords(960, 800, 1040)).toEqual({ headline: "Saves about $960 a month", range: "Between $800 and $1,040.", kind: "saves" });
    expect(savingWords(-300, -350, -250)).toEqual({ headline: "Costs about $300 more a month", range: "Between $250 and $350 more.", kind: "costs" });
    expect(savingWords(0, 0, 0).kind).toBe("same");
  });

  it("turns the table into cards on a phone: no fixed widths, a labelled cell for each column", async () => {
    renderAdvisor();
    const product = await row("Product");
    for (const label of ["People", "Plan now", "Our advice", "Try this", "Result"]) expect(within(product).getAllByText(label).length).toBeGreaterThan(0);
    expect(product.innerHTML).toContain("lg:grid");
    expect(product.innerHTML).toContain("lg:hidden");
  });
});

describe("Plan advisor: the sample company saves nothing", () => {
  const SAMPLE = "This is sample data, so nothing is saved here.";
  const watch = () => watchDemoWrites(server);
  it("Apply, save a scenario, save a reading, save an account and add an account show the blocked message and make no call", async () => {
    const w = watch();
    renderAdvisor("northwind", "admin", true);
    const product = await row("Product");
    await waitFor(() => expect(within(product).getByText("Claude Max")).toBeInTheDocument());
    await userEvent.selectOptions(within(product).getByLabelText("Try this: Product"), "p-pro");
    await userEvent.click(screen.getByRole("button", { name: "Apply" }));
    await userEvent.click(within(screen.getByRole("group", { name: "Update TokenHeron's records?" })).getByRole("button", { name: "Update our records" }));
    expect(w.blocked).toEqual([SAMPLE]);
    const panel = await screen.findByTestId("scenarios");
    await userEvent.type(within(panel).getByLabelText("Name for this scenario"), "Q1 plan");
    await userEvent.click(within(panel).getByRole("button", { name: "Save as a scenario" }));
    expect(w.blocked).toHaveLength(2);
    const form = await screen.findByTestId("readings");
    await userEvent.selectOptions(within(form).getByLabelText("Group"), "g-product");
    await userEvent.type(within(form).getByLabelText("Percent used"), "18");
    await userEvent.click(within(form).getByRole("button", { name: "Save this reading" }));
    expect(w.blocked).toHaveLength(3);
    const acc = await screen.findByTestId("accounts-editor");
    await userEvent.click(within(acc).getByRole("button", { name: "Save this account: Claude Max, Product" }));
    expect(w.blocked).toHaveLength(4);
    await userEvent.click(within(acc).getByRole("button", { name: "Add an account" }));
    await userEvent.click(within(acc).getByRole("button", { name: "Add this account" }));
    expect(w.blocked).toHaveLength(5);
    expect(w.writes.filter((x) => !x.endsWith("/advisor/whatif"))).toEqual([]);
    w.stop();
  });
  it("outside the sample the same actions still save", async () => {
    const w = watch();
    renderAdvisor();
    const form = await screen.findByTestId("readings");
    await userEvent.selectOptions(within(form).getByLabelText("Group"), "g-product");
    await userEvent.type(within(form).getByLabelText("Percent used"), "18");
    await userEvent.click(within(form).getByRole("button", { name: "Save this reading" }));
    expect(await within(form).findByRole("status")).toHaveTextContent("Saved.");
    expect(w.blocked).toEqual([]);
    expect(w.writes.length).toBeGreaterThan(0);
    w.stop();
  });
});

describe("Plan advisor: deeper advice", () => {
  it("shows the company summary, a verdict, the next best plan and a Why this advice breakdown", async () => {
    renderAdvisor();
    const summary = await screen.findByTestId("advisor-company-summary");
    expect(within(summary).getByText(/Groups to change/)).toBeInTheDocument();
    expect(within(summary).getByText(/Groups to keep as they are/)).toBeInTheDocument();
    const row = (await screen.findAllByText(/Next best/))[0].closest("[data-depth]") as HTMLElement;
    expect(row).toBeTruthy();
    await userEvent.click(within(row).getByRole("button", { name: /Show why this advice/ }));
    expect(within(row).getByText(/Confidence:/)).toBeInTheDocument();
  });
});
