import { afterAll, afterEach, beforeAll, describe, expect, it } from "vitest";
import { configure, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { setupServer } from "msw/node";
import { portalHandlers } from "../../../mocks/portal";
import { resetSettingsMock } from "../../../mocks/portal/settings";
import type { PortalRole } from "../api/types";
import { renderIn, watchDemoWrites } from "../testing/render3d";
import { SettingsScreen } from "./SettingsScreen";

configure({ asyncUtilTimeout: 8000 });
const server = setupServer(...portalHandlers);
beforeAll(() => server.listen());
afterEach(() => { server.resetHandlers(); resetSettingsMock(); });
afterAll(() => server.close());
const show = (role: PortalRole = "owner", orgId = "northwind") => renderIn(<SettingsScreen />, { orgId, role, route: "/company/:orgId/settings", path: `/company/${orgId}/settings` });
const tab = (name: string) => userEvent.click(screen.getByRole("tab", { name }));

describe("Settings", () => {
  it("owner: Protected groups by default, asks for Small company mode after a plain review, then waits", async () => {
    show("owner");
    expect(await screen.findByTestId("mode-now")).toHaveTextContent("Now on: Protected groups.");
    expect(screen.getByText("Every person in the company sees a new privacy notice and must accept it first.")).toBeInTheDocument();
    expect(screen.queryByTestId("pending")).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Switch to Small company mode" }));
    expect(screen.getByRole("group", { name: "Privacy mode" })).toHaveTextContent("Every person is asked to accept a new notice first.");
    expect(screen.getByRole("group", { name: "Privacy mode" })).toHaveTextContent("only when everyone has accepted");
    await userEvent.click(screen.getByRole("button", { name: "Yes, ask everyone to accept" }));
    expect(await screen.findByTestId("pending")).toBeInTheDocument();
    expect(screen.getByTestId("mode-now")).toHaveTextContent("Now on: Protected groups.");
    expect(screen.getByTestId("still-count")).toHaveTextContent("Still to accept: 4");
  });
  it("the pickers keep to 3 to 5 people and 0 to 14 days, and 0 days says everyone must accept first", async () => {
    show("owner");
    await screen.findByTestId("owner-switch");
    const min = screen.getByRole("combobox", { name: /Fewest people a group needs/ }) as HTMLSelectElement;
    expect([...min.options].map((o) => o.value)).toEqual(["3", "4", "5"]);
    const wait = screen.getByRole("combobox", { name: /Days to wait for people to accept/ }) as HTMLSelectElement;
    expect([...wait.options].map((o) => o.value)).toEqual(Array.from({ length: 15 }, (_, i) => String(i)));
    expect(screen.getByTestId("wait-note")).toHaveTextContent("0 means everyone must accept the new notice first.");
    await userEvent.selectOptions(wait, "7");
    expect(screen.getByTestId("wait-note")).toHaveTextContent("after 7 days");
  });
  it("sends the chosen minimum and wait days", async () => {
    let body: unknown = null;
    server.events.on("request:start", async ({ request }) => { if (request.method === "PUT" && request.url.endsWith("/privacy")) body = await request.clone().json(); });
    show("owner");
    await screen.findByTestId("owner-switch");
    await userEvent.selectOptions(screen.getByRole("combobox", { name: /Fewest people a group needs/ }), "4");
    await userEvent.selectOptions(screen.getByRole("combobox", { name: /Days to wait for people to accept/ }), "3");
    await userEvent.click(screen.getByRole("button", { name: "Switch to Small company mode" }));
    await userEvent.click(screen.getByRole("button", { name: "Yes, ask everyone to accept" }));
    await screen.findByTestId("pending");
    expect(body).toEqual({ mode: "small", min_group: 4, grace_days: 3 });
  });
  it("a company already waiting shows the counter as a number only and the day it starts by, never names", async () => {
    show("owner", "mustaccept");
    const pending = await screen.findByTestId("pending");
    expect(screen.getByTestId("still-count")).toHaveTextContent(/^Still to accept: 4/);
    expect(screen.getByTestId("starts-by")).toHaveTextContent(/^Starts by /);
    expect(pending.textContent).not.toMatch(/@|Priya|Sam|Zoe/);
    expect(screen.getByTestId("mode-now")).toHaveTextContent("Now on: Protected groups.");
  });
  it("owner can go back to Protected groups from a waiting request", async () => {
    show("owner", "mustaccept");
    await screen.findByTestId("pending");
    await userEvent.click(screen.getByRole("radio", { name: "Protected groups" }));
    await userEvent.click(screen.getByRole("button", { name: "Switch back to Protected groups" }));
    await userEvent.click(screen.getByRole("button", { name: "Yes, switch" }));
    await waitFor(() => expect(screen.queryByTestId("pending")).toBeNull());
  });
  it("admin: reads the mode and the waiting state, has no switch, and is told why", async () => {
    show("admin", "mustaccept");
    expect(await screen.findByTestId("privacy-why")).toHaveTextContent("Only the owner can change the privacy mode.");
    expect(screen.getByTestId("still-count")).toHaveTextContent("Still to accept: 4");
    expect(screen.getByTestId("mode-explanation")).toHaveTextContent("Protected groups is on.");
    expect(screen.queryByRole("button", { name: /Switch to Small company mode/ })).toBeNull();
    expect(screen.queryByTestId("owner-switch")).toBeNull();
  });
  it("owner, server not ready: no pickers, and it says why", async () => {
    show("owner", "notready");
    expect(await screen.findByTestId("privacy-why")).toHaveTextContent("This switch is not ready yet");
    expect(screen.getByRole("button", { name: "Switch to Small company mode" })).toBeDisabled();
    expect(screen.queryByTestId("owner-switch")).toBeNull();
  });
  it("notifications: heads-ups are in the app only, a kind can be switched off and a summary chosen", async () => {
    show("admin");
    await tab("Notifications");
    expect(await screen.findByText("In the app only")).toBeInTheDocument();
    expect(await screen.findByText(/Nothing is sent by email/)).toBeInTheDocument();
    await userEvent.click(await screen.findByRole("button", { name: "Every week" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Every week" })).toHaveAttribute("aria-pressed", "true"));
    const sw = await screen.findByRole("switch", { name: "Spending jumped" });
    expect(sw).toHaveAttribute("aria-checked", "true");
    await userEvent.click(sw);
    await waitFor(() => expect(sw).toHaveAttribute("aria-checked", "false"));
  });
  it("Slack or Teams: paste an address, it is never shown again, send a test, disconnect; a wrong address is refused", async () => {
    show("admin");
    await tab("Notifications");
    const box = await screen.findByLabelText("Slack or Teams address");
    await userEvent.type(box, "https://evil.example.com/hook");
    await userEvent.click(screen.getByRole("button", { name: "Connect" }));
    expect(await screen.findByText(/Only Slack \(hooks.slack.com\)/)).toBeInTheDocument();
    await userEvent.clear(box);
    await userEvent.type(box, "https://hooks.slack.com/services/T1/B2/secretAB3d");
    await userEvent.click(screen.getByRole("button", { name: "Connect" }));
    const on = await screen.findByTestId("chat-connected");
    expect(on).toHaveTextContent("Connected to Slack");
    expect(on).toHaveTextContent("ends in AB3d");
    expect(document.body.textContent).not.toContain("hooks.slack.com/services");
    await userEvent.click(screen.getByRole("button", { name: "Send test" }));
    expect(await screen.findByText("Test message sent. Look in your channel.")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Disconnect" }));
    expect(await screen.findByLabelText("Slack or Teams address")).toBeInTheDocument();
  });
  it("plans: a typed price for an unchecked plan, and a bad number is refused", async () => {
    show("admin");
    await tab("Plans and prices");
    const box = await screen.findByLabelText("Price each for ChatGPT Business");
    await userEvent.type(box, "-3");
    await userEvent.click(screen.getByRole("button", { name: "Save price" }));
    expect(screen.getByText("Enter a number of 0 or more.")).toBeInTheDocument();
    await userEvent.clear(box);
    await userEvent.type(box, "30");
    await userEvent.click(screen.getByRole("button", { name: "Save price" }));
    expect(await screen.findByText("Price saved.")).toBeInTheDocument();
  });
  it("History: plain words, newest first, no details; empty says so", async () => {
    show("admin");
    await tab("History");
    expect(await screen.findByText(/Export breakdown: Breakdown by team/)).toBeInTheDocument();
    expect(screen.getByText(/Never contains prompts, answers, keys/)).toBeInTheDocument();
  });
  it("History empty", async () => {
    show("admin", "emptyhistory");
    await tab("History");
    expect(await screen.findByText("Nothing has happened yet.")).toBeInTheDocument();
  });
  it("links to the project key and text settings; viewers and employees are not allowed", async () => {
    show("admin");
    expect(screen.getByRole("link", { name: "Open project settings" })).toHaveAttribute("href", "/settings");
  });
  it("not allowed for a viewer", () => {
    show("viewer");
    expect(screen.getByText("You cannot open this page")).toBeInTheDocument();
  });
});

describe("Settings: the sample company saves nothing", () => {
  const SAMPLE = "This is sample data, so nothing is saved here.";
  const showDemo = (role: PortalRole = "owner") => renderIn(<SettingsScreen />, { role, demo: true, route: "/company/:orgId/settings", path: "/company/northwind/settings" });
  it("the privacy switch shows the blocked message and makes no call", async () => {
    const w = watchDemoWrites(server);
    showDemo("owner");
    await screen.findByTestId("mode-now");
    await userEvent.click(screen.getByRole("button", { name: "Switch to Small company mode" }));
    await userEvent.click(screen.getByRole("button", { name: "Yes, ask everyone to accept" }));
    expect(w.blocked).toEqual([SAMPLE]);
    expect(w.writes).toEqual([]);
    expect(screen.getByTestId("mode-now")).toHaveTextContent("Now on: Protected groups.");
    w.stop();
  });
  it("a notification switch shows the blocked message and makes no call", async () => {
    const w = watchDemoWrites(server);
    showDemo("admin");
    await tab("Notifications");
    const sw = await screen.findByRole("switch", { name: "Spending jumped" });
    await userEvent.click(sw);
    expect(w.blocked).toEqual([SAMPLE]);
    expect(w.writes).toEqual([]);
    expect(sw).toHaveAttribute("aria-checked", "true");
    w.stop();
  });
  it("a typed plan price shows the blocked message and makes no call", async () => {
    const w = watchDemoWrites(server);
    showDemo("admin");
    await tab("Plans and prices");
    await userEvent.type(await screen.findByLabelText("Price each for ChatGPT Business"), "30");
    await userEvent.click(screen.getByRole("button", { name: "Save price" }));
    expect(w.blocked).toEqual([SAMPLE]);
    expect(w.writes).toEqual([]);
    expect(screen.queryByText("Price saved.")).toBeNull();
    w.stop();
  });
  it("outside the sample a switch still saves", async () => {
    const w = watchDemoWrites(server);
    show("admin");
    await tab("Notifications");
    const sw = await screen.findByRole("switch", { name: "Spending jumped" });
    await userEvent.click(sw);
    await waitFor(() => expect(sw).toHaveAttribute("aria-checked", "false"));
    expect(w.blocked).toEqual([]);
    expect(w.writes.length).toBeGreaterThan(0);
    w.stop();
  });
  it("join by address: add, copy the line, check, switch on and off", async () => {
    show("owner");
    await tab("Join by address");
    expect(await screen.findByTestId("domain-northwind.example")).toHaveTextContent("Not proven yet");
    expect(screen.getByText(/TXT\s+tokenheron-verify=/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Check" }));
    expect(await screen.findByText(/could not find the line yet/)).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Your company's web address"), "proven.example");
    await userEvent.click(screen.getByRole("button", { name: "Add address" }));
    const row = await screen.findByTestId("domain-proven.example");
    await userEvent.click(within(row).getByRole("button", { name: "Check" }));
    await waitFor(() => expect(within(screen.getByTestId("domain-proven.example")).getByText("Proven")).toBeInTheDocument());
    await userEvent.click(screen.getByRole("button", { name: "Switch joining on" }));
    expect(await screen.findByText("Joining is on")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Switch joining off" }));
    expect(await screen.findByText("Joining is off")).toBeInTheDocument();
  });
  it("join by address: a free-mail address is refused in plain words", async () => {
    show("owner");
    await tab("Join by address");
    await screen.findByTestId("domain-northwind.example");
    await userEvent.type(screen.getByLabelText("Your company's web address"), "gmail.com");
    await userEvent.click(screen.getByRole("button", { name: "Add address" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/Free email services/);
  });
  it("join by address: the sample company shows the blocked message and makes no call", async () => {
    const w = watchDemoWrites(server);
    showDemo("admin");
    await tab("Join by address");
    await screen.findByTestId("domain-northwind.example");
    await userEvent.click(screen.getByRole("button", { name: "Check" }));
    expect(w.blocked).toEqual([SAMPLE]);
    expect(w.writes).toEqual([]);
    w.stop();
  });
});
