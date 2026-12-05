import { afterAll, afterEach, beforeAll, describe, expect, it } from "vitest";
import { configure, screen, within } from "@testing-library/react";
import { setupServer } from "msw/node";
import { portalHandlers } from "../../../mocks/portal";
import type { PortalRole } from "../api/types";
import { renderIn, stubClipboard } from "../testing/render3d";
import { ManagerScreen } from "./ManagerScreen";
import userEvent from "@testing-library/user-event";

configure({ asyncUtilTimeout: 8000 });
const server = setupServer(...portalHandlers);
beforeAll(() => server.listen());
afterEach(() => server.resetHandlers());
afterAll(() => server.close());
const show = (orgId = "manager", role: PortalRole = "manager") => renderIn(<ManagerScreen />, { orgId, role, route: "/company/:orgId/manager", path: `/company/${orgId}/manager` });

describe("Manager view", () => {
  it("scopes to the manager's group, read only, with hidden groups explained", async () => {
    show();
    const strip = await screen.findByTestId("scope-strip");
    expect(strip).toHaveTextContent("You can see: Engineering");
    expect(strip).toHaveTextContent("Company numbers are not shown.");
    expect(strip).toHaveTextContent("Read only");
    const kids = await screen.findByTestId("children");
    expect(within(kids).getAllByText("Platform").length).toBeGreaterThan(0);
    expect(kids.querySelector("[data-hidden-group='Mobile']")).not.toBeNull();
    expect(document.querySelector("[data-subtitle='manager']")).toHaveTextContent(/^For managers/);
    expect(screen.queryByText("Operations")).toBeNull();
  });
  it("shares a link, and says so when copying is refused", async () => {
    stubClipboard("refuse");
    show();
    await userEvent.click(await screen.findByRole("button", { name: "Share this view with my admin" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Your browser would not let us copy.");
  });
  it("employees are not allowed; errors are plain", async () => {
    show("manager", "employee");
    expect(screen.getByText("You cannot open this page")).toBeInTheDocument();
  });
  it("a plain error", async () => {
    show("error");
    expect(await screen.findByText("We could not load this.")).toBeInTheDocument();
  });
});
