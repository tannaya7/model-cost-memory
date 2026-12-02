import { afterAll, afterEach, beforeAll, describe, expect, it } from "vitest";
import { configure, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { setupServer } from "msw/node";
import { portalHandlers } from "../../../mocks/portal";
import { resetMeMock } from "../../../mocks/portal/me";
import { renderIn, stubClipboard, watchDemoWrites } from "../testing/render3d";
import { IncludeSwitch } from "./IncludeSwitch";
import { LeaveCompany } from "./LeaveCompany";
import { MeScreen } from "./MeScreen";

configure({ asyncUtilTimeout: 8000 });
const server = setupServer(...portalHandlers);
beforeAll(() => server.listen());
afterEach(() => { server.resetHandlers(); resetMeMock(); });
afterAll(() => server.close());
const show = (orgId = "northwind", role: "employee" | "admin" = "employee", demo = false) => renderIn(<MeScreen />, { orgId, role, demo, route: "/company/:orgId/me", path: `/company/${orgId}/me` });

describe("Your own view", () => {
  it("shows only your own numbers, the band, tips, and who the page is for", async () => {
    show();
    expect(await screen.findByText("Your spend")).toBeInTheDocument();
    expect(document.querySelector("[data-subtitle='me']")).toHaveTextContent(/^For you: your own AI use/);
    expect(screen.getByText("Your AI calls")).toBeInTheDocument();
    expect(screen.getByText("Model you use most")).toBeInTheDocument();
    expect(screen.getByTestId("band-shown")).toHaveTextContent("Shown only because 5 or more people in Engineering use AI.");
    expect(screen.getByTestId("band-shown")).toHaveTextContent("You are a little below your group's usual use.");
    expect(within(screen.getByTestId("tips-card")).getByText(/about \$28 less a month/)).toBeInTheDocument();
    expect(screen.getByTestId("connect-status")).toHaveTextContent("Received");
  });

  it("hides the band below the minimum and says why in plain words", async () => {
    show("small");
    expect(await screen.findByTestId("band-hidden")).toHaveTextContent("Your team's average is hidden because fewer than 5 people in your team use AI.");
    expect(screen.queryByTestId("band-shown")).toBeNull();
  });

  it("says so when you are not in a group", async () => {
    show("nogroup");
    expect(await screen.findByTestId("no-group")).toHaveTextContent("Your admin has not put you in a group yet.");
  });

  it("before the first call: tiles say No calls yet, the setup is open and waiting", async () => {
    show("empty");
    expect(await screen.findAllByText("No calls yet")).not.toHaveLength(0);
    expect(screen.getByTestId("connect-status")).toHaveTextContent("Waiting for your first call");
    expect(await screen.findByTestId("setup-line")).toHaveTextContent("npx tokenheron join");
    expect(screen.getByTestId("check-line")).toHaveTextContent("npx tokenheron check");
    expect(screen.getByTestId("undo-line")).toHaveTextContent("npx tokenheron undo");
  });

  it("copy tells the truth when the browser refuses", async () => {
    stubClipboard("refuse");
    show("empty");
    await userEvent.click(await screen.findByRole("button", { name: "Copy line" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Your browser would not let us copy.");
  });

  it("shows the consent text and the status, and the switch turns On and Off in words", async () => {
    show();
    const sw = await screen.findByRole("switch", { name: "Include my personal projects in team totals" });
    expect(screen.getByTestId("consent-text")).toHaveTextContent("Nobody can see it is you. You can turn it off any time. Turning it off affects future numbers, not past ones.");
    expect(screen.getByTestId("include-state")).toHaveTextContent("Off");
    expect(screen.getByTestId("include-status")).toHaveTextContent("0 of 2 of your personal projects count toward Engineering.");
    await userEvent.click(sw);
    await waitFor(() => expect(screen.getByTestId("include-state")).toHaveTextContent("On"));
    expect(screen.getByTestId("include-status")).toHaveTextContent("2 of 2");
    await userEvent.click(sw);
    await waitFor(() => expect(screen.getByTestId("include-state")).toHaveTextContent("Off"));
  });

  it("lists what the company can and cannot see, and opens the notice", async () => {
    show();
    const card = await screen.findByTestId("can-see");
    expect(card).toHaveTextContent("Team totals, only when 5 or more people use AI together.");
    expect(card).toHaveTextContent("What you type.");
    expect(card).toHaveTextContent("Your own numbers.");
    await userEvent.click(within(card).getByRole("button", { name: "Read it" }));
    expect(await screen.findByText("What is never seen")).toBeInTheDocument();
  });

  it("asks before leaving, and the sample company cannot be left", async () => {
    show();
    await userEvent.click(await screen.findByRole("button", { name: "Leave company" }));
    expect(screen.getByRole("group", { name: "Leave this company" })).toHaveTextContent("You can only come back with a new invite.");
  });
  it("disables leaving in the sample company", async () => {
    show("northwind", "admin", true);
    expect(await screen.findByRole("button", { name: "Leave company" })).toBeDisabled();
  });

  it("shows a plain error and a not-allowed state", async () => {
    show("error");
    expect(await screen.findByText("We could not load this.")).toBeInTheDocument();
  });
  it("a refusal reads as not allowed", async () => {
    show("forbidden");
    expect(await screen.findByText("You cannot open this page")).toBeInTheDocument();
  });
});

describe("Your own view: the sample company saves nothing", () => {
  const SAMPLE = "This is sample data, so nothing is saved here.";
  const path = { route: "/company/:orgId/me", path: "/company/northwind/me" };
  it("the include switch shows the blocked message and makes no call", async () => {
    const w = watchDemoWrites(server);
    renderIn(<IncludeSwitch orgId="northwind" demo={false} />, { role: "employee", demo: true, ...path });
    await userEvent.click(await screen.findByRole("switch", { name: "Include my personal projects in team totals" }));
    expect(w.blocked).toEqual([SAMPLE]);
    expect(w.writes).toEqual([]);
    expect(screen.getByTestId("include-state")).toHaveTextContent("Off");
    w.stop();
  });
  it("leaving shows the blocked message and makes no call", async () => {
    const w = watchDemoWrites(server);
    renderIn(<LeaveCompany orgId="northwind" demo={false} />, { role: "employee", demo: true, ...path });
    await userEvent.click(screen.getByRole("button", { name: "Leave company" }));
    const ask = screen.getByRole("group", { name: "Leave this company" });
    await userEvent.click(within(ask).getByRole("button", { name: "Yes, leave" }));
    expect(w.blocked).toEqual([SAMPLE]);
    expect(w.writes).toEqual([]);
    w.stop();
  });
  it("outside the sample the include switch still saves", async () => {
    const w = watchDemoWrites(server);
    show();
    await userEvent.click(await screen.findByRole("switch", { name: "Include my personal projects in team totals" }));
    await waitFor(() => expect(screen.getByTestId("include-state")).toHaveTextContent("On"));
    expect(w.blocked).toEqual([]);
    expect(w.writes.length).toBeGreaterThan(0);
    w.stop();
  });
});
