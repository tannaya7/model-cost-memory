import { afterAll, afterEach, beforeAll, describe, expect, it } from "vitest";
import { configure, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { setupServer } from "msw/node";
import { portalHandlers } from "../../../mocks/portal";
import { resetTreeMock } from "../../../mocks/portal/tree";
import type { PortalRole } from "../api/types";
import { PortalContext } from "../shell/context";
import { TreeScreen } from "./TreeScreen";
import { watchDemoWrites } from "../testing/render3d";

configure({ asyncUtilTimeout: 8000 });
const server = setupServer(...portalHandlers);
beforeAll(() => server.listen());
afterEach(() => {
  server.resetHandlers();
  resetTreeMock();
  Object.defineProperty(window, "innerWidth", { value: 1024, configurable: true });
});
afterAll(() => server.close());

function renderTree(opts: { org?: string; role?: PortalRole; search?: string; demo?: boolean } = {}) {
  const { org = "northwind", role = "admin", search = "", demo = false } = opts;
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const ctx = { orgId: org, orgName: "Northwind Labs", base: `/company/${org}`, role, demo };
  return render(
    <QueryClientProvider client={client}>
      <PortalContext.Provider value={ctx}>
        <MemoryRouter initialEntries={[`/company/${org}/tree${search}`]}>
          <Routes>
            <Route path="/company/:orgId/tree" element={<TreeScreen />} />
            <Route path="/company/:orgId/me" element={<p>your own view</p>} />
          </Routes>
        </MemoryRouter>
      </PortalContext.Provider>
    </QueryClientProvider>,
  );
}
const item = (name: string) => screen.findByRole("treeitem", { name });

describe("Company layout: the screen", () => {
  it("shows loading, then the tree and who the page is for", async () => {
    renderTree();
    expect(screen.getByRole("status")).toHaveTextContent("Loading your numbers.");
    expect(await item("Northwind Labs")).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 1, name: "Company layout" })).toBeInTheDocument();
    expect(screen.getByText("For admins: arrange your company into groups and open any group to see its numbers.")).toBeInTheDocument();
  });

  it("opens a group: tiles with what they include, models mix, limit, plan fit and breadcrumb", async () => {
    renderTree({ search: "?node=g-platform" });
    const panel = await screen.findByTestId("group-panel");
    const tiles = await within(panel).findByTestId("tree-tiles");
    for (const name of ["Spend", "Calls", "Cost per good answer", "Saving found"]) {
      expect(within(tiles).getByRole("heading", { name })).toBeInTheDocument();
      expect(within(tiles).getByRole("button", { name: `What does this mean? ${name}` })).toBeInTheDocument();
    }
    expect(within(tiles).getByText("Not reported")).toBeInTheDocument();
    expect(within(tiles).getByText(/at list price, not an invoice, including every group inside/)).toBeInTheDocument();
    expect(within(panel).getByText("5 or more people used AI here")).toBeInTheDocument();
    expect(within(panel).getByText("Models mix")).toBeInTheDocument();
    expect(within(panel).getByText("Lasts")).toBeInTheDocument();
    expect(within(panel).getByText("Seems to fit")).toBeInTheDocument();
    const crumbs = within(panel).getByRole("navigation", { name: "Where this group sits" });
    expect(within(crumbs).getByRole("button", { name: "Engineering" })).toBeInTheDocument();
    expect(within(crumbs).getByText("Platform")).toHaveAttribute("aria-current", "page");
  });

  it("a shown parent says it includes smaller groups and lists the hidden child with the plain reason, no figure", async () => {
    renderTree({ search: "?node=g-platform" });
    const panel = await screen.findByTestId("group-panel");
    const kids = await within(panel).findByRole("heading", { name: /Groups inside/ });
    expect(kids).toBeInTheDocument();
    expect(within(panel).getAllByText("Includes smaller groups").length).toBeGreaterThan(0);
    const hidden = panel.querySelector("[data-hidden-group='Billing']") as HTMLElement;
    expect(hidden).toHaveTextContent("Hidden for privacy");
    expect(hidden).toHaveTextContent("Hidden to protect privacy: fewer than 5 people.");
    expect(hidden.textContent).not.toMatch(/\$|%/);
    await userEvent.setup().click(within(hidden).getByRole("button", { name: "Why?" }));
    expect(hidden).toHaveTextContent("Their use is still counted in the company total.");
  });

  it("a hidden group shows only the hidden text, never a number", async () => {
    renderTree({ search: "?node=g-design" });
    const panel = await screen.findByTestId("group-panel");
    const box = await waitFor(() => {
      const el = panel.querySelector("[data-state='hidden']") as HTMLElement;
      expect(el).toBeTruthy();
      return el;
    });
    expect(box).toHaveTextContent("Hidden to protect privacy: fewer than 5 people.");
    expect(within(panel).queryByTestId("tree-tiles")).toBeNull();
    expect(box.textContent).not.toMatch(/\$|%/);
    expect(within(panel).getByRole("button", { name: "Try the period 90 days" })).toBeInTheDocument();
  });

  it("a group held back after a move says why in plain words", async () => {
    renderTree({ search: "?node=g-ml" });
    expect(await screen.findByText("Someone joined or moved here in the last 7 days, so numbers are held back for now.")).toBeInTheDocument();
  });

  it("merges small groups into 'Other small groups' so the total adds up", async () => {
    renderTree({ search: "?node=g-sales" });
    const row = await waitFor(() => {
      const el = document.querySelector("[data-row='other-small-groups']") as HTMLElement;
      expect(el).toBeTruthy();
      return el;
    });
    expect(row).toHaveTextContent("Other small groups");
    expect(row).toHaveTextContent("$");
  });

  it("a project whose roles are all hidden points to Breakdown by role", async () => {
    renderTree({ search: "?node=g-web" });
    const note = await waitFor(() => {
      const el = document.querySelector("[data-part='roles-hidden']") as HTMLElement;
      expect(el).toBeTruthy();
      return el;
    });
    expect(note).toHaveTextContent("Roles inside this project are hidden for privacy (fewer than 5 people each).");
    expect(within(note).getByRole("link", { name: "See roles across the whole company" })).toHaveAttribute("href", expect.stringContaining("/company/northwind/breakdown?by=role"));
    expect(document.querySelectorAll("[data-hidden-group]").length).toBe(4);
  });

  it("has a table twin for the spend chart", async () => {
    const user = userEvent.setup();
    renderTree({ search: "?node=g-infra" });
    await user.click(await screen.findByRole("button", { name: "Show as a table" }));
    expect(screen.getByRole("table")).toBeInTheDocument();
  });
});

describe("Company layout: keyboard", () => {
  it("moves with arrows, opens and closes with Right and Left, picks with Enter and jumps by typing", async () => {
    const user = userEvent.setup();
    renderTree();
    const root = await item("Northwind Labs");
    expect(screen.getByRole("tree", { name: "Groups in your company" })).toBeInTheDocument();
    expect(root).toHaveAttribute("aria-expanded", "true");
    root.focus();
    await user.keyboard("{ArrowDown}");
    const eng = await item("Engineering, Department");
    expect(eng).toHaveFocus();
    expect(eng).toHaveAttribute("aria-level", "2");
    expect(eng).toHaveAttribute("aria-expanded", "true");
    await user.keyboard("{ArrowLeft}");
    await waitFor(() => expect(eng).toHaveAttribute("aria-expanded", "false"));
    expect(screen.queryByRole("treeitem", { name: "Platform, Team" })).toBeNull();
    await user.keyboard("{ArrowRight}");
    await waitFor(() => expect(screen.getByRole("treeitem", { name: "Platform, Team" })).toBeInTheDocument());
    await user.keyboard("{ArrowRight}");
    expect(screen.getByRole("treeitem", { name: "Platform, Team" })).toHaveFocus();
    await user.keyboard("{ArrowLeft}");
    expect(eng).toHaveFocus();
    await user.keyboard("{Enter}");
    await waitFor(() => expect(eng).toHaveAttribute("aria-selected", "true"));
    await user.keyboard("su");
    expect(screen.getByRole("treeitem", { name: "Support, Department" })).toHaveFocus();
    await user.keyboard("{End}");
    expect(screen.getByRole("treeitem", { name: "Operations, Department" })).toHaveFocus();
    await user.keyboard("{Home}");
    expect(root).toHaveFocus();
  });

  it("marks hidden groups with the words for a screen reader, not colour alone", async () => {
    renderTree();
    expect(await item("Design, Department, hidden for privacy")).toBeInTheDocument();
    expect(screen.getByText("A lock means fewer than 5 people used AI there.")).toBeInTheDocument();
  });

  it("search narrows the tree to matching groups", async () => {
    const user = userEvent.setup();
    renderTree();
    await item("Northwind Labs");
    await user.type(screen.getByRole("searchbox"), "billing");
    expect(await item("Billing, Team, hidden for privacy")).toBeInTheDocument();
    expect(screen.queryByRole("treeitem", { name: "Support, Department" })).toBeNull();
  });
});

describe("Company layout: roles", () => {
  it("an admin can edit: strip, rename, move with its warning, and delete only an empty group", async () => {
    const user = userEvent.setup();
    renderTree({ search: "?node=g-core" });
    await user.click(await screen.findByRole("button", { name: "Edit" }));
    const strip = screen.getByText("You are editing the layout.");
    expect(strip).toBeInTheDocument();
    const bar = await waitFor(() => {
      const el = document.querySelector("[data-part='edit-bar']") as HTMLElement;
      expect(el).toBeTruthy();
      return el;
    });
    expect(within(bar).getByRole("button", { name: "Delete" })).toBeDisabled();
    expect(within(bar).getByText("Move or delete the groups inside first.")).toBeInTheDocument();

    await user.click(within(bar).getByRole("button", { name: "Move" }));
    const dialog = screen.getByRole("dialog", { name: "Move Core API" });
    expect(within(dialog).getByText(/For the next 7 days, numbers for the groups it leaves and joins may be hidden/)).toBeInTheDocument();
    expect(within(dialog).getByText(/Past numbers follow the company layout as it is now/)).toBeInTheDocument();
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).toBeNull();

    await user.click(within(bar).getByRole("button", { name: "Rename" }));
    const rename = screen.getByRole("dialog", { name: "Rename Core API" });
    const input = within(rename).getByLabelText("Group name");
    await user.clear(input);
    await user.type(input, "Core services");
    await user.click(within(rename).getByRole("button", { name: "Save the new name" }));
    expect(await screen.findByRole("treeitem", { name: "Core services, Team" })).toBeInTheDocument();
  });

  it("moving a group changes where it sits in the tree", async () => {
    const user = userEvent.setup();
    renderTree({ search: "?node=g-infra" });
    await user.click(await screen.findByRole("button", { name: "Edit" }));
    await user.click(await screen.findByRole("button", { name: "Move" }));
    const dialog = screen.getByRole("dialog", { name: "Move Infra" });
    await user.selectOptions(within(dialog).getByLabelText("Move it inside"), "Support");
    await user.click(within(dialog).getByRole("button", { name: "Move Infra" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    await waitFor(() => expect(screen.getByRole("treeitem", { name: "Infra, Team" })).toHaveAttribute("aria-level", "3"));
  });

  it("deletes an empty group after asking, with the plain consequence", async () => {
    const user = userEvent.setup();
    renderTree({ search: "?node=g-search" });
    await user.click(await screen.findByRole("button", { name: "Edit" }));
    await user.click(await screen.findByRole("button", { name: "Delete" }));
    const dialog = screen.getByRole("dialog", { name: "Delete Search?" });
    expect(dialog).toHaveTextContent("People in it move up to Core API. Past numbers stay in the company total.");
    await user.click(within(dialog).getByRole("button", { name: "Delete Search" }));
    await waitFor(() => expect(screen.queryByRole("treeitem", { name: "Search, Team" })).toBeNull());
  });

  it("adds a group inside the picked one", async () => {
    const user = userEvent.setup();
    renderTree({ search: "?node=g-infra" });
    await user.click(await screen.findByRole("button", { name: "Edit" }));
    await user.click((await screen.findAllByRole("button", { name: "Add a group inside Infra" }))[0]);
    const dialog = screen.getByRole("dialog", { name: "Add a group inside Infra" });
    await user.type(within(dialog).getByLabelText("Group name"), "Networking");
    await user.click(within(dialog).getByRole("button", { name: "Add this group" }));
    expect(await screen.findByRole("treeitem", { name: /^Networking/ })).toBeInTheDocument();
  });

  it("a viewer can look but not change: no Edit button", async () => {
    renderTree({ org: "viewer", role: "viewer", search: "?node=g-infra" });
    await screen.findByTestId("group-panel");
    expect(screen.queryByRole("button", { name: "Edit" })).toBeNull();
    expect(screen.getByText("You can look but not change the layout.")).toBeInTheDocument();
  });

  it("a manager sees only their group, with the scope strip, and cannot edit", async () => {
    renderTree({ org: "manager", role: "manager" });
    expect(await screen.findByText("You can see: Engineering")).toBeInTheDocument();
    expect(screen.getByText("For managers: your group and the groups inside it, nothing else.")).toBeInTheDocument();
    expect(screen.queryByRole("treeitem", { name: "Support, Department" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Edit" })).toBeNull();
    expect(screen.queryByRole("link", { name: "Check in Plan advisor" })).toBeNull();
    expect(await screen.findByTestId("group-panel")).toBeInTheDocument();
  });

  it("an employee is told the page is not for them", async () => {
    renderTree({ role: "employee" });
    expect(await screen.findByText("You cannot open this page")).toBeInTheDocument();
    expect(screen.queryByRole("tree")).toBeNull();
  });
});

describe("Company layout: other states", () => {
  it("a company with no groups says so and offers the first one", async () => {
    renderTree({ org: "empty" });
    expect(await screen.findByText("No groups yet")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Add a group" })).toBeInTheDocument();
  });

  it("a failed load says nothing was lost and can try again", async () => {
    renderTree({ org: "error" });
    expect(await screen.findByText("We could not load this.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
  });

  it("a refusal from the server shows the not-allowed panel", async () => {
    renderTree({ org: "forbidden" });
    expect(await screen.findByText("You cannot open this page")).toBeInTheDocument();
  });
});

describe("Company layout: a phone (390px)", () => {
  it("starts with the list, opens a group full screen, and has a way back", async () => {
    Object.defineProperty(window, "innerWidth", { value: 390, configurable: true });
    const user = userEvent.setup();
    renderTree();
    const tree = await screen.findByRole("tree");
    expect(screen.getByTestId("layout-tree")).toBe(tree);
    expect(screen.queryByTestId("group-panel")).toBeNull();
    expect(document.querySelector("[data-screen='tree']")).toHaveAttribute("data-phone", "yes");
    await user.click(await item("Support, Department"));
    expect(await screen.findByTestId("group-panel")).toBeInTheDocument();
    expect(screen.queryByRole("tree")).toBeNull();
    await user.click(screen.getByRole("button", { name: /Back to the list/ }));
    expect(await screen.findByRole("tree")).toBeInTheDocument();
    expect(document.querySelector("[data-screen='tree']")?.className).toContain("min-w-0");
  });
});

describe("Company layout: the sample company saves nothing", () => {
  const SAMPLE = "This is sample data, so nothing is saved here.";
  it("add, rename, move and delete show the blocked message and make no call", async () => {
    const w = watchDemoWrites(server);
    const user = userEvent.setup();
    renderTree({ search: "?node=g-infra", demo: true });
    await user.click(await screen.findByRole("button", { name: "Edit" }));
    await user.click((await screen.findAllByRole("button", { name: "Add a group inside Infra" }))[0]);
    let dialog = screen.getByRole("dialog", { name: "Add a group inside Infra" });
    await user.type(within(dialog).getByLabelText("Group name"), "Networking");
    await user.click(within(dialog).getByRole("button", { name: "Add this group" }));
    expect(w.blocked).toEqual([SAMPLE]);
    await user.keyboard("{Escape}");
    await user.click(await screen.findByRole("button", { name: "Move" }));
    dialog = screen.getByRole("dialog", { name: "Move Infra" });
    await user.selectOptions(within(dialog).getByLabelText("Move it inside"), "Support");
    await user.click(within(dialog).getByRole("button", { name: "Move Infra" }));
    expect(w.blocked).toHaveLength(2);
    await user.keyboard("{Escape}");
    await user.click(screen.getByRole("button", { name: "Rename" }));
    dialog = screen.getByRole("dialog", { name: "Rename Infra" });
    await user.clear(within(dialog).getByLabelText("Group name"));
    await user.type(within(dialog).getByLabelText("Group name"), "Platform ops");
    await user.click(within(dialog).getByRole("button", { name: "Save the new name" }));
    expect(w.blocked).toHaveLength(3);
    expect(w.writes).toEqual([]);
    w.stop();
  });
  it("delete shows the blocked message and makes no call", async () => {
    const w = watchDemoWrites(server);
    const user = userEvent.setup();
    renderTree({ search: "?node=g-search", demo: true });
    await user.click(await screen.findByRole("button", { name: "Edit" }));
    await user.click(await screen.findByRole("button", { name: "Delete" }));
    await user.click(within(screen.getByRole("dialog", { name: "Delete Search?" })).getByRole("button", { name: "Delete Search" }));
    expect(w.blocked).toEqual([SAMPLE]);
    expect(w.writes).toEqual([]);
    expect(screen.getByRole("treeitem", { name: "Search, Team" })).toBeInTheDocument();
    w.stop();
  });
  it("outside the sample an add still goes to the server", async () => {
    const w = watchDemoWrites(server);
    const user = userEvent.setup();
    renderTree({ search: "?node=g-infra" });
    await user.click(await screen.findByRole("button", { name: "Edit" }));
    await user.click((await screen.findAllByRole("button", { name: "Add a group inside Infra" }))[0]);
    const dialog = screen.getByRole("dialog", { name: "Add a group inside Infra" });
    await user.type(within(dialog).getByLabelText("Group name"), "Networking");
    await user.click(within(dialog).getByRole("button", { name: "Add this group" }));
    expect(await screen.findByRole("treeitem", { name: /^Networking/ })).toBeInTheDocument();
    expect(w.blocked).toEqual([]);
    expect(w.writes.length).toBeGreaterThan(0);
    w.stop();
  });
});
