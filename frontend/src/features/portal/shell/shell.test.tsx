import { describe, expect, it } from "vitest";
import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderWithProviders } from "../../../test/render";
import type { PortalRole } from "../api/types";
import { BottomBar } from "./BottomBar";
import { navFor, phoneSplit } from "./nav";
import { SampleBanner } from "./SampleBanner";
import { Sidebar } from "./Sidebar";

const labels = (role: PortalRole) => navFor(role, "/company/x").map((i) => i.label);

describe("the menu by role", () => {
  it("shows an admin every page, with the layout page called Company layout", () => {
    expect(labels("admin")).toEqual(["Home", "Company layout", "Breakdown", "Models", "Plan advisor", "Alerts", "Exports", "People", "Settings", "Your own view"]);
  });
  it("leaves out what a role cannot open", () => {
    expect(labels("owner")).toEqual(labels("admin"));
    expect(labels("manager")).toEqual(["Home", "Company layout", "Breakdown", "Models", "Plan advisor", "Alerts", "People", "Your own view"]);
    expect(labels("viewer")).toEqual(["Home", "Company layout", "Breakdown", "Models", "Plan advisor", "Alerts", "Your own view"]);
    expect(labels("employee")).toEqual(["Your own view"]);
  });
  it("points every item under the company's address", () => {
    expect(navFor("admin", "/demo/company/northwind").every((i) => i.to.startsWith("/demo/company/northwind/"))).toBe(true);
  });
  it("puts four places in the phone bar and the rest under More", () => {
    const { main, more } = phoneSplit(navFor("admin", "/c"));
    expect(main.map((i) => i.label)).toEqual(["Home", "Company layout", "Breakdown", "Plan advisor"]);
    expect(more.map((i) => i.label)).toEqual(["Models", "Alerts", "Exports", "People", "Settings", "Your own view"]);
  });
});

describe("Sidebar", () => {
  it("lists the pages as links, marks the open page, and shows the alert count and the saving dot in words", () => {
    renderWithProviders(<Sidebar items={navFor("admin", "/company/x")} orgName="Acme" companies={[]} orgId="x" demo={false} badges={{ alerts: 2, saving: true }} />, { route: "/company/x/home" });
    const nav = screen.getByRole("navigation", { name: "Company pages" });
    expect(within(nav).getByRole("link", { name: /^Home/ })).toHaveAttribute("aria-current", "page");
    expect(within(nav).getByRole("link", { name: /Alerts.*2.*open/ })).toBeInTheDocument();
    expect(within(nav).getByRole("link", { name: /Plan advisor.*a saving was found/ })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open my projects" })).toHaveAttribute("href", "/projects");
  });

  it("offers a switch only when the person is in more than one company", () => {
    const items = navFor("admin", "/company/a");
    const one = renderWithProviders(<Sidebar items={items} orgName="A" companies={[{ id: "a", name: "A" }]} orgId="a" demo={false} badges={{ alerts: 0, saving: false }} />);
    expect(screen.queryByRole("combobox")).toBeNull();
    one.unmount();
    renderWithProviders(<Sidebar items={items} orgName="A" companies={[{ id: "a", name: "A" }, { id: "b", name: "B" }]} orgId="a" demo={false} badges={{ alerts: 0, saving: false }} />);
    expect(screen.getByRole("combobox", { name: "Company" })).toHaveValue("a");
  });
});

describe("BottomBar", () => {
  it("opens the rest of the pages under More, by keyboard, and closes with Escape", async () => {
    const user = userEvent.setup();
    renderWithProviders(<BottomBar items={navFor("admin", "/company/x")} />, { route: "/company/x/home" });
    const more = screen.getByRole("button", { name: "More pages" });
    expect(screen.queryByRole("link", { name: "Settings" })).toBeNull();
    more.focus();
    await user.keyboard("{Enter}");
    expect(screen.getByRole("link", { name: "Settings" })).toHaveAttribute("href", "/company/x/settings");
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("link", { name: "Settings" })).toBeNull();
  });
  it("has no More for a person with nothing left over", () => {
    renderWithProviders(<BottomBar items={navFor("employee", "/c")} />);
    expect(screen.queryByRole("button", { name: /More/ })).toBeNull();
  });
});

describe("SampleBanner", () => {
  it("says SAMPLE DATA and that nothing is saved", () => {
    renderWithProviders(<SampleBanner />);
    expect(screen.getByText("SAMPLE DATA")).toBeInTheDocument();
    expect(screen.getByText(/Nothing you do here is saved/)).toBeInTheDocument();
  });
});
