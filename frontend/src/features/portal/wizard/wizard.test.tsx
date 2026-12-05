import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it } from "vitest";
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { configure } from "@testing-library/react";
import { setupServer } from "msw/node";
import { portalHandlers } from "../../../mocks/portal";
import { renderIn } from "../testing/render3d";
import { DRAFT_KEY, loadDraft } from "./draft";
import { Step6FirstCalls } from "./Step6FirstCalls";
import { WizardScreen } from "./WizardScreen";
import { monthlyTotal } from "./Step3Plans";
import { addGroup, optionsFrom, problem, removeGroup, template, toBulk } from "./tree";

configure({ asyncUtilTimeout: 8000 }); // a busy computer can be slow to answer
const server = setupServer(...portalHandlers);
beforeAll(() => server.listen());
beforeEach(() => { try { localStorage.clear(); } catch { /* ok */ } });
afterEach(() => server.resetHandlers());
afterAll(() => server.close());

const at = (search = "") => ({ route: "/company/new", path: `/company/new${search}`, orgId: "" });
const words = { emptyName: "empty", sameName: "same", tooMany: "many" };

describe("the layout helpers", () => {
  it("builds the four templates and puts parents before the groups inside them", () => {
    expect(template("startup").map((g) => g.name)).toEqual(["Tech", "Product", "Design", "Sales", "Operations"]);
    expect(template("blank")).toEqual([]);
    expect(toBulk(template("agency")).map((g) => g.name)).toEqual(["Clients", "Client A", "Client B", "Studio", "Design", "Dev", "Strategy"]);
    expect(optionsFrom(template("enterprise")).map((o) => o.path)).toContain("Division > Department > Team > Project");
  });
  it("removes a group with the groups inside it and explains a repeated or empty name", () => {
    expect(removeGroup(template("agency"), "a-clients").map((g) => g.name)).toEqual(["Studio", "Design", "Dev", "Strategy"]);
    expect(problem(addGroup(template("startup"), null, "tech"), words)).toBe("same");
    expect(problem(addGroup([], null, " "), words)).toBe("empty");
  });
  it("adds typed seats times typed price, and nothing for pay per use", () => {
    expect(monthlyTotal([{ plan: "x", otherName: "", seats: "8", price: "100" }, { plan: "y", otherName: "", seats: "4", price: "20.5" }, { plan: "api", otherName: "", seats: "6", price: "" }])).toBe(882);
  });
});

describe("the wizard (a real company)", () => {
  it("walks the steps, saves a draft in the browser and shows the rail", async () => {
    const user = userEvent.setup();
    renderIn(<WizardScreen />, at());
    expect(screen.getByText("For the person setting up the company. It takes about 15 minutes and you can stop and return.")).toBeInTheDocument();
    expect(screen.getByText("Step 1 of 6")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Next" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Type a name for your company.");
    await user.type(screen.getByLabelText("What is your company called?"), "Acme Studio");
    await user.click(screen.getByRole("checkbox", { name: "Who needs which plan" }));
    await user.click(screen.getByRole("button", { name: "Next" }));
    expect(await screen.findByText("Step 2 of 6")).toBeInTheDocument();
    expect(screen.getByText("2. Your layout").closest("li")).toHaveAttribute("aria-current", "step");
    expect(loadDraft()?.name).toBe("Acme Studio");
    expect(loadDraft()?.orgId).toMatch(/^org-new/);
    await user.click(screen.getByRole("button", { name: "Use this: Startup" }));
    expect(screen.getByRole("textbox", { name: "Rename Tech" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Remove Operations" }));
    await user.click(within(screen.getByRole("group", { name: "Remove Operations" })).getByRole("button", { name: "Remove Operations" }));
    expect(screen.queryByRole("textbox", { name: "Rename Operations" })).toBeNull();
    await user.click(screen.getByRole("button", { name: "Next" }));
    expect(await screen.findByText("Step 3 of 6")).toBeInTheDocument();
    expect(loadDraft()?.treeSaved).toBe(true);
  });

  it("names a taken company in plain words", async () => {
    const user = userEvent.setup();
    renderIn(<WizardScreen />, at());
    await user.type(screen.getByLabelText("What is your company called?"), "Taken");
    await user.click(screen.getByRole("button", { name: "Next" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("That name is taken in your account. Add a word, for example 'Acme Studio EU'.");
  });

  it("resumes from the saved draft and can start over", async () => {
    localStorage.setItem(DRAFT_KEY, JSON.stringify({ v: 1, step: 3, name: "Acme Studio", interests: [], orgId: "org-x", template: "startup", groups: template("startup"), treeSaved: true, created: { "s-tech": "m1" }, plans: {}, plansSaved: false }));
    const user = userEvent.setup();
    renderIn(<WizardScreen />, at());
    expect(screen.getByText("Step 3 of 6")).toBeInTheDocument();
    expect(screen.getByTestId("wizard-resumed")).toHaveTextContent("We kept your place from last time.");
    await user.click(screen.getByRole("button", { name: "Start over" }));
    expect(screen.getByText("Step 1 of 6")).toBeInTheDocument();
    expect(localStorage.getItem(DRAFT_KEY)).toBeNull();
  });

  it("works when the browser blocks storage", async () => {
    const real = Storage.prototype.setItem;
    Storage.prototype.setItem = () => { throw new Error("blocked"); };
    try {
      const user = userEvent.setup();
      renderIn(<WizardScreen />, at());
      await user.type(screen.getByLabelText("What is your company called?"), "Acme");
      await user.click(screen.getByRole("button", { name: "Next" }));
      expect(await screen.findByText("Step 2 of 6")).toBeInTheDocument();
    } finally { Storage.prototype.setItem = real; }
  });

  it("step 3 asks for a typed price when the price is not checked, totals the month, and checks seats", async () => {
    localStorage.setItem(DRAFT_KEY, JSON.stringify({ v: 1, step: 3, name: "A", interests: [], orgId: "org-x", template: "startup", groups: template("startup").slice(0, 2), treeSaved: true, created: { "s-tech": "m1", "s-product": "m2" }, plans: {}, plansSaved: false }));
    const user = userEvent.setup();
    renderIn(<WizardScreen />, at());
    const plan = await screen.findByRole("combobox", { name: "Plan (what you pay for): Tech" });
    await waitFor(() => expect(within(plan).getAllByRole("option").length).toBeGreaterThan(3));
    await user.selectOptions(plan, "other");
    await user.type(screen.getByLabelText("Seats: Tech"), "8");
    await user.type(screen.getByLabelText("Price each a month: Tech"), "100");
    expect(screen.getAllByText("Price not checked by us. Type yours.").length).toBeGreaterThan(0);
    expect(screen.getByTestId("monthly-total")).toHaveTextContent("Monthly total today: $800");
    await user.type(screen.getByLabelText("Seats: Tech"), "x");
    expect(screen.getAllByRole("alert")[0]).toHaveTextContent("Seats must be a whole number, 0 or more.");
  });

  it("step 4 and 5 show the bulk invite and the setup line with its hints", async () => {
    localStorage.setItem(DRAFT_KEY, JSON.stringify({ v: 1, step: 5, name: "A", interests: [], orgId: "org-x", template: null, groups: [], treeSaved: true, created: {}, plans: {}, plansSaved: true }));
    renderIn(<WizardScreen />, at());
    expect(await screen.findByText("Connect your team's AI tools")).toBeInTheDocument();
    expect(screen.getByTestId("setup-line")).toHaveTextContent("npx tokenheron join <code>");
    expect(screen.getByTestId("python-line")).toHaveTextContent("python -m tokenheron join <code>");
    expect(screen.getByTestId("undo-line")).toHaveTextContent("npx tokenheron undo");
    expect(screen.getByTestId("check-line")).toHaveTextContent("npx tokenheron check");
  });
});

describe("step 6: waiting for the first call", () => {
  it("shows the real server's words (none, some, all) with no numbers, and never a number for a small group", async () => {
    renderIn(<Step6FirstCalls orgId="northwind" demo={false} command="npx tokenheron join <code>" />);
    const eng = (await screen.findByText("Engineering")).closest("li") as HTMLElement;
    expect(eng).toHaveTextContent("Connected: All");
    expect(within(eng).getByText("received")).toBeInTheDocument();
    const design = screen.getByText("Design").closest("li") as HTMLElement;
    expect(design.textContent).not.toMatch(/\d/);
    expect(within(design).getByText("waiting")).toBeInTheDocument();
    expect(screen.getByText("This page updates by itself. You can leave; we keep counting.")).toBeInTheDocument();
  });
  it("shows the help card when nothing arrives", async () => {
    renderIn(<Step6FirstCalls orgId="empty" demo={false} command="x" helpAfterMs={20} />);
    expect(await screen.findByTestId("first-call-help")).toHaveTextContent("Did they sign in with the company email?");
  });
});

describe("the wizard as a sample", () => {
  it("runs steps 1 to 3 without saving, shows steps 4 to 6 with sample values, and Finish says nothing is saved", async () => {
    const user = userEvent.setup();
    let wrote = 0;
    server.events.on("request:start", ({ request }) => { if (request.method !== "GET") wrote += 1; });
    renderIn(<WizardScreen />, at("?demo=1"));
    expect(screen.getByTestId("wizard-sample-note")).toBeInTheDocument();
    await user.type(screen.getByLabelText("What is your company called?"), "Sample Co");
    await user.click(screen.getByRole("button", { name: "Next" }));
    await user.click(await screen.findByRole("button", { name: "Use this: Startup" }));
    await user.click(screen.getByRole("button", { name: "Next" }));
    await user.click(await screen.findByRole("button", { name: "Skip" }));
    expect(await screen.findByText("Who should join?")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Skip, I will do this later" }));
    expect(screen.getByTestId("setup-line")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Next" }));
    expect(await screen.findByText("Product")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Go to Home" }));
    expect(localStorage.getItem(DRAFT_KEY)).toBeNull();
    expect(wrote).toBe(0);
    server.events.removeAllListeners();
  });
});

describe("the wizard on a phone (390 px)", () => {
  it("puts the rail above the step, lets it scroll inside itself, and never makes the page wider", () => {
    Object.defineProperty(window, "innerWidth", { value: 390, configurable: true });
    renderIn(<WizardScreen />, at());
    const main = document.querySelector("[data-screen='wizard']") as HTMLElement;
    expect(main).toHaveClass("min-w-0");
    expect(main).toHaveClass("w-full");
    const rail = screen.getByRole("navigation", { name: "Setup steps" });
    expect(rail.querySelector("ol")).toHaveClass("overflow-x-auto");
    expect(rail.parentElement?.className).toContain("flex-col");
  });
});
