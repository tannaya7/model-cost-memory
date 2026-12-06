import { afterAll, afterEach, beforeAll, describe, expect, it } from "vitest";
import { configure, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { setupServer } from "msw/node";
import { portalHandlers } from "../../../mocks/portal";
import { resetAlertsMock } from "../../../mocks/portal/alerts";
import type { PortalRole } from "../api/types";
import { renderIn } from "../testing/render3d";
import { AlertsScreen } from "./AlertsScreen";

configure({ asyncUtilTimeout: 8000 });
const server = setupServer(...portalHandlers);
beforeAll(() => server.listen());
afterEach(() => (server.resetHandlers(), resetAlertsMock()));
afterAll(() => server.close());
const show = (orgId = "northwind", role: PortalRole = "admin") => renderIn(<AlertsScreen />, { orgId, role, route: "/company/:orgId/alerts", path: `/company/${orgId}/alerts` });

describe("Alerts", () => {
  it("names each kind in plain words with a severity pill, most urgent first", async () => {
    show();
    const list = await screen.findByTestId("alert-list");
    const items = within(list).getAllByRole("listitem");
    expect(items[0]).toHaveTextContent("Needs you now");
    expect(items[0]).toHaveTextContent("went over its weekly plan limit");
    expect(list).toHaveTextContent("looks too big");
    expect(list).toHaveTextContent("Spending jumped");
    expect(list).toHaveTextContent("A model is being shut down");
    expect(document.querySelector("[data-subtitle='alerts']")).toHaveTextContent(/^For admins and managers/);
    expect(within(list).getAllByRole("link", { name: "Open the group" })).toHaveLength(5);
  });
  it("empty: all quiet", async () => {
    show("empty");
    expect(await screen.findByText("All quiet")).toBeInTheDocument();
    expect(screen.getByText("We will tell you if something needs you.")).toBeInTheDocument();
  });
  it("error and not-allowed states", async () => {
    show("error");
    expect(await screen.findByText("We could not load this.")).toBeInTheDocument();
  });
  it("a viewer can read; an employee cannot", async () => {
    show("northwind", "employee");
    expect(await screen.findByText("You cannot open this page")).toBeInTheDocument();
  });
  it("a viewer reads the list", async () => {
    show("northwind", "viewer");
    expect(await screen.findByTestId("alert-list")).toBeInTheDocument();
  });
  it("snoozing one alert hides it, lists it as hidden for now, and waking it brings it back", async () => {
    show("snoozeorg");
    const list = await screen.findByTestId("alert-list");
    const before = within(list).getAllByRole("listitem").length;
    await userEvent.click(within(list).getAllByRole("button", { name: "Hide for 7 days" })[0]);
    await waitFor(() => expect(within(screen.getByTestId("alert-list")).getAllByRole("listitem")).toHaveLength(before - 1));
    const asleep = await screen.findByTestId("asleep-list");
    expect(asleep).toHaveTextContent("Hidden for now");
    await userEvent.click(within(asleep).getByRole("button", { name: "Show it again" }));
    await waitFor(() => expect(within(screen.getByTestId("alert-list")).getAllByRole("listitem")).toHaveLength(before));
    expect(screen.queryByTestId("asleep-list")).toBeNull();
  });
  it("muting a kind hides every alert of that kind until it is turned back on", async () => {
    show("muteorg");
    const list = await screen.findByTestId("alert-list");
    const before = within(list).getAllByRole("listitem").length;
    await userEvent.click(within(list).getAllByRole("button", { name: "Stop showing this kind" })[0]);
    const muted = await screen.findByTestId("muted-list");
    expect(muted).toHaveTextContent("Kinds you stopped showing");
    expect(within(screen.getByTestId("alert-list")).getAllByRole("listitem").length).toBeLessThan(before);
    await userEvent.click(within(muted).getByRole("button", { name: "Turn back on" }));
    await waitFor(() => expect(within(screen.getByTestId("alert-list")).getAllByRole("listitem")).toHaveLength(before));
  });
});
