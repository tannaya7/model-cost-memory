import { afterAll, afterEach, beforeAll, describe, expect, it } from "vitest";
import { screen } from "@testing-library/react";
import { setupServer } from "msw/node";
import { portalHandlers } from "../../../mocks/portal";
import type { PortalRole } from "../api/types";
import { renderIn } from "../testing/render3d";
import { ExportsScreen } from "./ExportsScreen";

const server = setupServer(...portalHandlers);
beforeAll(() => server.listen());
afterEach(() => server.resetHandlers());
afterAll(() => server.close());
const show = (role: PortalRole) => renderIn(<ExportsScreen />, { role, route: "/company/:orgId/exports", path: "/company/northwind/exports" });

describe("Exports", () => {
  it("says what is inside each download and that no person fields exist", () => {
    show("admin");
    expect(screen.getByTestId("no-person")).toHaveTextContent("No person fields");
    expect(screen.getAllByText("Inside: counts, model names, cost and group names.")).toHaveLength(5);
    expect(screen.getAllByText("Not inside: prompts, answers or people.")).toHaveLength(5);
    expect(screen.getAllByText("A group with fewer than 5 people is written as a Hidden row, with no numbers.").length).toBeGreaterThan(0);
    expect(document.querySelector("[data-subtitle='exports']")).toHaveTextContent(/^For admins and finance/);
    expect(screen.getByRole("button", { name: /^Download$/ })).toBeEnabled();
  });
  it("marks the downloads that are not built yet", () => {
    show("owner");
    expect(screen.getAllByText("Not ready yet")).toHaveLength(4);
  });
  it("is not for managers, viewers or employees", () => {
    for (const r of ["manager", "viewer", "employee"] as const) {
      const { unmount } = show(r);
      expect(screen.getByText("You cannot open this page")).toBeInTheDocument();
      unmount();
    }
  });
});
