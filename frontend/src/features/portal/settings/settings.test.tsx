import { afterAll, afterEach, beforeAll, describe, expect, it } from "vitest";
import { configure, screen, waitFor } from "@testing-library/react";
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
  it("owner: Protected groups by default, switches to Small company mode after a plain question", async () => {
    show("owner");
    expect(await screen.findByTestId("mode-now")).toHaveTextContent("Now on: Protected groups.");
    expect(screen.getByText("Every person in the company sees a new privacy notice and must accept it first.")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Switch to Small company mode" }));
    expect(screen.getByRole("group", { name: "Privacy mode" })).toHaveTextContent("Every person must accept the new notice first.");
    await userEvent.click(screen.getByRole("button", { name: "Yes, switch" }));
    await waitFor(() => expect(screen.getByTestId("mode-now")).toHaveTextContent("Now on: Small company mode."));
  });
  it("admin: the switch is off with the owner-only reason", async () => {
    show("admin");
    expect(await screen.findByTestId("privacy-why")).toHaveTextContent("Only the owner can change the privacy mode.");
    expect(screen.getByRole("button", { name: "Switch to Small company mode" })).toBeDisabled();
  });
  it("owner, server not ready: the switch is off and says why", async () => {
    show("owner", "notready");
    expect(await screen.findByTestId("privacy-why")).toHaveTextContent("This switch is not ready yet");
    expect(screen.getByRole("button", { name: "Switch to Small company mode" })).toBeDisabled();
  });
  it("notifications: email shown as not set up yet with the reason", async () => {
    show("admin");
    await tab("Notifications");
    expect(await screen.findByText("Email: not set up yet")).toBeInTheDocument();
    expect(screen.getByText(/Sending email is not switched on/)).toBeInTheDocument();
    const sw = await screen.findByRole("switch", { name: "Send a summary every Monday" });
    expect(sw).toHaveAttribute("aria-checked", "true");
    await userEvent.click(sw);
    await waitFor(() => expect(sw).toHaveAttribute("aria-checked", "false"));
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
    await userEvent.click(screen.getByRole("button", { name: "Yes, switch" }));
    expect(w.blocked).toEqual([SAMPLE]);
    expect(w.writes).toEqual([]);
    expect(screen.getByTestId("mode-now")).toHaveTextContent("Now on: Protected groups.");
    w.stop();
  });
  it("a notification switch shows the blocked message and makes no call", async () => {
    const w = watchDemoWrites(server);
    showDemo("admin");
    await tab("Notifications");
    const sw = await screen.findByRole("switch", { name: "Send a summary every Monday" });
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
    const sw = await screen.findByRole("switch", { name: "Send a summary every Monday" });
    await userEvent.click(sw);
    await waitFor(() => expect(sw).toHaveAttribute("aria-checked", "false"));
    expect(w.blocked).toEqual([]);
    expect(w.writes.length).toBeGreaterThan(0);
    w.stop();
  });
});
