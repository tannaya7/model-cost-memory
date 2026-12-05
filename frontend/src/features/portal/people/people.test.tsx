import { afterAll, afterEach, beforeAll, describe, expect, it } from "vitest";
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { configure } from "@testing-library/react";
import { setupServer } from "msw/node";
import { portalHandlers } from "../../../mocks/portal";
import { resetPeopleMock } from "../../../mocks/portal/people";
import { renderIn, stubClipboard, watchDemoWrites } from "../testing/render3d";
import { PeopleScreen } from "./PeopleScreen";
import { BulkInvite } from "./BulkInvite";
import { PeopleTable } from "./PeopleTable";
import { buildRows, isEmail, MAX_BULK, parseCsv, parseEmails } from "./parse";
import { groupOptions } from "./types";

configure({ asyncUtilTimeout: 8000 }); // a busy computer can be slow to answer
const server = setupServer(...portalHandlers);
beforeAll(() => server.listen());
afterEach(() => { server.resetHandlers(); resetPeopleMock(); });
afterAll(() => server.close());

const GROUPS = groupOptions([
  { group_id: "g-tech", parent_id: null, name: "Tech", kind: null, depth: 1, position: 0, plan_name: null, status: "unknown" },
  { group_id: "g-plat", parent_id: "g-tech", name: "Platform", kind: null, depth: 2, position: 0, plan_name: null, status: "unknown" },
]);
const msgs = { badAddress: "bad", listedTwice: "twice", groupMissing: (n: string) => `no ${n}` };

describe("reading a list of people", () => {
  it("accepts emails split by lines, commas, semicolons and spaces, and checks the address", () => {
    expect(parseEmails("ana@a.co, ben@a.co;cleo@a.co\ndan@a.co").map((r) => r.email)).toEqual(["ana@a.co", "ben@a.co", "cleo@a.co", "dan@a.co"]);
    expect(isEmail("dan@acme")).toBe(false);
    expect(isEmail("ana@acme.com")).toBe(true);
  });
  it("marks a bad address and a repeated one, and keeps at most 200 rows", () => {
    const { rows } = buildRows(parseEmails("a@x.co dan@acme A@x.co"), GROUPS, msgs);
    expect(rows.map((r) => r.problem)).toEqual([null, "bad", "twice"]);
    const many = Array.from({ length: 230 }, (_, i) => `p${i}@x.co`).join(" ");
    const built = buildRows(parseEmails(many), GROUPS, msgs);
    expect(built.rows).toHaveLength(MAX_BULK);
    expect(built.cut).toBe(true);
  });
  it("reads a CSV with a header, either separator and a group column; an unknown group is a note, not a failure", () => {
    const raw = parseCsv("﻿group;email\nTech;ana@x.co\nNope;ben@x.co\n")!;
    const { rows } = buildRows(raw, GROUPS, msgs);
    expect(rows[0].groupId).toBe("g-tech");
    expect(rows[1].groupId).toBeNull();
    expect(rows[1].note).toBe("no Nope");
    expect(parseCsv("hello\nworld")).toBeNull();
  });
  it("writes a group's place as Tech > Platform", () => {
    expect(GROUPS.map((g) => g.path)).toEqual(["Tech", "Tech > Platform"]);
  });
});

describe("bulk invite", () => {
  it("shows a preview with plain-word results from a dry run, then makes only the good rows", async () => {
    const user = userEvent.setup();
    renderIn(<BulkInvite orgId="northwind" groups={GROUPS} />);
    await user.type(screen.getByRole("textbox", { name: "Email addresses" }), "new@x.co dan@acme ben@northwind.example.invalid");
    await user.click(screen.getByRole("button", { name: "Check the list" }));
    expect(screen.getByTestId("bulk-preview-title")).toHaveTextContent("Preview (3 found, 2 problems)");
    expect(await screen.findByText("Already in this company")).toBeInTheDocument();
    expect(screen.getByText("Not a valid address")).toBeInTheDocument();
    const make = await screen.findByRole("button", { name: "Make 1 invite" });
    await waitFor(() => expect(make).toBeEnabled());
    await user.click(make);
    expect(await screen.findByText("1 invite made")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Copy link new@x.co" })).toBeInTheDocument();
    expect(screen.getByText("Each link works once, for that email address only, for 7 days. You can always make a new one.")).toBeInTheDocument();
  });
  it("sets one group for all selected rows and takes a row out", async () => {
    const user = userEvent.setup();
    renderIn(<BulkInvite orgId="northwind" groups={GROUPS} />);
    await user.type(screen.getByRole("textbox", { name: "Email addresses" }), "a@x.co b@x.co");
    await user.click(screen.getByRole("button", { name: "Check the list" }));
    await user.click(screen.getByRole("checkbox", { name: "Select a@x.co" }));
    await user.selectOptions(screen.getByRole("combobox", { name: "Set the same group for all selected" }), "g-tech");
    await user.click(screen.getByRole("button", { name: "Apply group" }));
    expect(screen.getByRole("combobox", { name: "Group for a@x.co" })).toHaveValue("g-tech");
    expect(screen.getByRole("combobox", { name: "Group for b@x.co" })).toHaveValue("");
    await user.click(screen.getByRole("button", { name: "Take b@x.co out of the list" }));
    expect(screen.queryByText("b@x.co")).toBeNull();
  });
  it("says 200 at a time when a longer list is pasted", async () => {
    const user = userEvent.setup();
    renderIn(<BulkInvite orgId="northwind" groups={GROUPS} demo />);
    const box = screen.getByRole("textbox", { name: "Email addresses" });
    await user.click(box);
    await user.paste(Array.from({ length: 210 }, (_, i) => `p${i}@x.co`).join(" "));
    await user.click(screen.getByRole("button", { name: "Check the list" }));
    expect(screen.getByRole("note")).toHaveTextContent("You can make 200 invites at a time.");
    expect(screen.getByTestId("bulk-preview-title")).toHaveTextContent("Preview (200 found, 0 problems)");
  });
  it("in the sample company makes nothing and says so", async () => {
    const user = userEvent.setup();
    renderIn(<BulkInvite orgId="northwind" groups={GROUPS} demo />);
    await user.type(screen.getByRole("textbox", { name: "Email addresses" }), "a@x.co");
    await user.click(screen.getByRole("button", { name: "Check the list" }));
    await user.click(screen.getByRole("button", { name: "Make 1 invite" }));
    expect(await screen.findByText("Sample: nothing was made and nothing was sent.")).toBeInTheDocument();
  });
});

describe("People: roles and who sees it", () => {
  it("lists people with their group, role and status; a person without a name shows the email", async () => {
    renderIn(<PeopleScreen />, { role: "owner" });
    const row = await screen.findByText("Ana Pires");
    expect(row).toBeInTheDocument();
    expect(screen.getByText("cleo@northwind.example.invalid", { selector: "span.block" })).toBeInTheDocument();
    expect(screen.getByText("For admins: who is in the company and where they sit. Never how much anyone used AI.")).toBeInTheDocument();
    expect(screen.getAllByText("Joined").length).toBeGreaterThan(0);
    expect(screen.getByText("This page shows who is here and where they sit. It never shows how much anyone used AI.")).toBeInTheDocument();
    expect(screen.queryByText(/\$/)).toBeNull();
  });
  it("an owner changes a role; an admin cannot make an admin", async () => {
    const user = userEvent.setup();
    const { unmount } = renderIn(<PeopleScreen />, { role: "owner" });
    const select = await screen.findByRole("combobox", { name: "Role: Ana Pires" });
    await user.selectOptions(select, "viewer");
    expect(await screen.findByText("Ana Pires is now Viewer.")).toBeInTheDocument();
    unmount();
    renderIn(<PeopleScreen />, { role: "admin" });
    const sel = await screen.findByRole("combobox", { name: "Role: Ben Ito" });
    expect(within(sel).getByRole("option", { name: "Admin" })).toBeDisabled();
  });
  it("choosing Manager asks which group they look after", async () => {
    const user = userEvent.setup();
    renderIn(<PeopleScreen />, { role: "owner" });
    await user.selectOptions(await screen.findByRole("combobox", { name: "Role: Ana Pires" }), "manager");
    const ask = await screen.findByRole("group", { name: "Which group do they look after?" });
    // The button stays disabled until the group list has arrived; a slow CI machine clicks before that and the click does nothing.
    const make = within(ask).getByRole("button", { name: "Make manager" });
    await waitFor(() => expect(make).toBeEnabled(), { timeout: 15000 });
    await user.click(make);
    // Two awaited round trips (save, then refetch) come first; a slow CI machine needs more than the 1 s default.
    expect(await screen.findByText("Ana Pires is now Manager.", undefined, { timeout: 15000 })).toBeInTheDocument();
  });
  it("a manager reads names and places only: no role boxes, no remove, no keys banner", async () => {
    renderIn(<PeopleScreen />, { role: "manager" });
    await screen.findByText("Ana Pires");
    expect(screen.queryByRole("combobox", { name: /Role:/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /^Remove/ })).toBeNull();
    expect(screen.queryByTestId("keys-banner")).toBeNull();
    expect(screen.getByText("You see the people in your group and the groups inside it. Names and places only.")).toBeInTheDocument();
    expect(screen.queryByText(/@/)).toBeNull(); // no email address, even when an answer carries one
  });
  it("an employee and a viewer do not get this screen", () => {
    renderIn(<PeopleScreen />, { role: "employee" });
    expect(screen.getByText("You cannot open this page")).toBeInTheDocument();
    expect(screen.queryByTestId("people-table")).toBeNull();
  });
  it("remove asks to type the email, then offers the departure choices", async () => {
    const user = userEvent.setup();
    renderIn(<PeopleScreen />, { role: "owner" });
    await user.click(await screen.findByRole("button", { name: "Remove Ben Ito" }));
    const confirm = screen.getByRole("group", { name: "Remove Ben Ito" });
    const next = within(confirm).getByRole("button", { name: "Next: choose what happens to their totals" });
    expect(next).toBeDisabled();
    await user.type(within(confirm).getByRole("textbox"), "ben@northwind.example.invalid");
    await user.click(next);
    expect(await screen.findByText("Keep the totals, with no name.")).toBeInTheDocument();
  });
  it("empty: just the owner says so; error says nothing was lost", async () => {
    const a = renderIn(<PeopleScreen />, { orgId: "empty", role: "owner", path: "/company/empty/people" });
    expect(await screen.findByText("Just you so far")).toBeInTheDocument();
    a.unmount();
    renderIn(<PeopleScreen />, { orgId: "error", role: "owner", path: "/company/error/people" });
    expect(await screen.findByText("We could not load this.")).toBeInTheDocument();
  });
  it("every column has a hint button", async () => {
    renderIn(<PeopleScreen />, { role: "owner" });
    await screen.findByText("Ana Pires");
    for (const n of ["Group", "Role", "Status"]) expect(screen.getByRole("button", { name: `What does this mean? ${n}` })).toBeInTheDocument();
  });
  it("shows the roles table with the two fixed rows locked", async () => {
    const user = userEvent.setup();
    renderIn(<PeopleScreen />, { role: "admin" });
    await user.click(await screen.findByRole("tab", { name: "Roles" }));
    const t = screen.getByTestId("roles-matrix");
    expect(within(t).getByText("What each role can do")).toBeInTheDocument();
    expect(within(t).getByText("NEVER, for anyone (locked)")).toBeInTheDocument();
    expect(within(t).getByText("NEVER, except the person themselves (locked)")).toBeInTheDocument();
  });
});

describe("keys to review", () => {
  it("names the projects and never shows a key", async () => {
    renderIn(<PeopleScreen />, { role: "admin" });
    const banner = await screen.findByTestId("keys-banner");
    expect(banner).toHaveTextContent("Mo Larsen");
    expect(banner).toHaveTextContent("Support chatbot, Nightly batch");
    expect(banner.textContent).not.toMatch(/th_live|sk-/);
  });
  it("is not shown when there is nothing to review", async () => {
    renderIn(<PeopleScreen />, { orgId: "nokeys", role: "admin", path: "/company/nokeys/people" });
    await screen.findByText("Ana Pires");
    expect(screen.queryByTestId("keys-banner")).toBeNull();
  });
});

describe("invites and the lost-link fix", () => {
  const open = async (role: "admin" | "owner" = "admin") => {
    const user = userEvent.setup();
    renderIn(<PeopleScreen />, { role, path: "/company/northwind/people?tab=invites" });
    const zoe = await screen.findByText("zoe@northwind.example.invalid");
    return { user, zoe: zoe.closest("li") as HTMLElement };
  };
  it("shows invite status in plain words and only the right buttons for each", async () => {
    const { zoe } = await open();
    expect(within(zoe).getByText("Waiting")).toBeInTheDocument();
    expect(within(zoe).getByRole("button", { name: /^Copy link/ })).toBeInTheDocument();
    const old = screen.getByText("old@northwind.example.invalid").closest("li") as HTMLElement;
    expect(within(old).getByText("Expired")).toBeInTheDocument();
    expect(within(old).queryByRole("button", { name: /^Copy link/ })).toBeNull();
    expect(within(old).getByRole("button", { name: /^Make a new link/ })).toBeInTheDocument();
    const sam = screen.getByText("sam@northwind.example.invalid").closest("li") as HTMLElement;
    expect(within(sam).getByText("Joined")).toBeInTheDocument();
    expect(within(sam).queryByRole("button")).toBeNull();
  });
  it("Copy link works again and says who the link is for", async () => {
    const { user, zoe } = await open();
    const copied = stubClipboard("ok");
    await user.click(within(zoe).getByRole("button", { name: "Copy link zoe@northwind.example.invalid" }));
    expect(await screen.findByText("Link copied. It works once, for zoe@northwind.example.invalid only.")).toBeInTheDocument();
    expect(copied[0]).toMatch(/\/join\/token-i-zoe/);
  });
  it("when the browser refuses to copy, the link is shown to copy by hand", async () => {
    const { user, zoe } = await open();
    stubClipboard("refuse");
    await user.click(within(zoe).getByRole("button", { name: "Copy link zoe@northwind.example.invalid" }));
    expect(await within(zoe).findByText(/Your browser would not let us copy/)).toBeInTheDocument();
    expect((within(zoe).getByRole("textbox", { name: "Link for zoe@northwind.example.invalid" }) as HTMLInputElement).value).toContain("/join/token-i-zoe");
  });
  it("an older link that cannot be shown says to make a new link, and Make a new link replaces it after a check", async () => {
    const { user } = await open();
    stubClipboard("ok");
    const lost = screen.getByText("lost@northwind.example.invalid").closest("li") as HTMLElement;
    await user.click(within(lost).getByRole("button", { name: /^Copy link/ }));
    expect(await within(lost).findByRole("alert")).toHaveTextContent("This older link can no longer be shown. Make a new link.");
    await user.click(within(lost).getByRole("button", { name: /^Make a new link/ }));
    expect(within(lost).getByText("The old link will stop working. Send the new one.")).toBeInTheDocument();
    await user.click(within(lost).getByRole("button", { name: "Make a new link" }));
    expect(await screen.findByText(/New link made and copied. The old one stopped working./)).toBeInTheDocument();
  });
  it("withdraw asks first, then cancels the invite", async () => {
    const { user, zoe } = await open();
    await user.click(within(zoe).getByRole("button", { name: /^Withdraw/ }));
    expect(within(zoe).getByText("This cancels the invite. The link stops working.")).toBeInTheDocument();
    await user.click(within(zoe).getByRole("button", { name: "Withdraw" }));
    expect(await screen.findByText("Invite withdrawn.")).toBeInTheDocument();
    await waitFor(() => expect(within(screen.getByText("zoe@northwind.example.invalid").closest("li") as HTMLElement).getByText("Withdrawn")).toBeInTheDocument());
  });
  it("copy all waiting links puts one line per link on the clipboard", async () => {
    const { user } = await open();
    const copied = stubClipboard("ok");
    await user.click(screen.getByRole("button", { name: "Copy all waiting links" }));
    await screen.findByText("1 links copied, one per line with the email.", {}, { timeout: 8000 });
    expect(copied[0]).toContain("zoe@northwind.example.invalid\t");
  });
});

describe("People on a phone (390 px)", () => {
  it("stacks each person as a card, with nothing wider than the screen", async () => {
    Object.defineProperty(window, "innerWidth", { value: 390, configurable: true });
    renderIn(<PeopleScreen />, { role: "owner" });
    await screen.findByText("Ana Pires");
    expect(document.querySelector("[data-screen='people']")).toHaveClass("min-w-0");
    const li = document.querySelector("[data-person='Ana Pires'] > div") as HTMLElement;
    expect(li.className).toContain("grid-cols-1");
    expect(li.className).toMatch(/md:grid-cols/);
    for (const el of Array.from(document.querySelectorAll<HTMLElement>("[style]"))) if (el.style.width.endsWith("px")) expect(parseFloat(el.style.width)).toBeLessThanOrEqual(390);
  });
});

describe("People: the sample company saves nothing", () => {
  const SAMPLE = "This is sample data, so nothing is saved here.";
  it("changing a role and removing a person show the blocked message and make no call", async () => {
    const w = watchDemoWrites(server);
    const user = userEvent.setup();
    renderIn(<PeopleTable orgId="northwind" canEdit canMakeAdmin onInvite={() => undefined} />, { role: "owner", demo: true });
    await user.selectOptions(await screen.findByRole("combobox", { name: "Role: Ana Pires" }), "viewer");
    expect(w.blocked).toEqual([SAMPLE]);
    expect(screen.queryByText("Ana Pires is now Viewer.")).toBeNull();
    await user.click(screen.getByRole("button", { name: "Remove Ben Ito" }));
    const confirm = screen.getByRole("group", { name: "Remove Ben Ito" });
    await user.type(within(confirm).getByRole("textbox"), "ben@northwind.example.invalid");
    await user.click(within(confirm).getByRole("button", { name: "Next: choose what happens to their totals" }));
    expect(w.blocked).toHaveLength(2);
    expect(screen.queryByText("Keep the totals, with no name.")).toBeNull();
    expect(w.writes).toEqual([]);
    w.stop();
  });
  it("making a new link and withdrawing an invite show the blocked message and make no call", async () => {
    const w = watchDemoWrites(server);
    const user = userEvent.setup();
    renderIn(<PeopleScreen />, { role: "admin", demo: true, path: "/company/northwind/people?tab=invites" });
    const zoe = (await screen.findByText("zoe@northwind.example.invalid")).closest("li") as HTMLElement;
    await user.click(within(zoe).getByRole("button", { name: /^Withdraw/ }));
    await user.click(within(zoe).getByRole("button", { name: "Withdraw" }));
    expect(w.blocked).toEqual([SAMPLE]);
    const old = screen.getByText("old@northwind.example.invalid").closest("li") as HTMLElement;
    await user.click(within(old).getByRole("button", { name: /^Make a new link/ }));
    await user.click(within(old).getByRole("button", { name: "Make a new link" }));
    expect(w.blocked).toHaveLength(2);
    expect(w.writes).toEqual([]);
    w.stop();
  });
  it("making invites in bulk shows the blocked message and makes no call", async () => {
    const w = watchDemoWrites(server);
    const user = userEvent.setup();
    renderIn(<BulkInvite orgId="northwind" groups={GROUPS} demo />, { demo: true });
    await user.type(screen.getByRole("textbox", { name: "Email addresses" }), "a@x.co");
    await user.click(screen.getByRole("button", { name: "Check the list" }));
    await user.click(screen.getByRole("button", { name: "Make 1 invite" }));
    expect(w.blocked).toEqual([SAMPLE]);
    expect(screen.queryByText("Sample: nothing was made and nothing was sent.")).toBeNull();
    expect(w.writes).toEqual([]);
    w.stop();
  });
  it("outside the sample a role change still saves", async () => {
    const w = watchDemoWrites(server);
    const user = userEvent.setup();
    renderIn(<PeopleScreen />, { role: "owner" });
    await user.selectOptions(await screen.findByRole("combobox", { name: "Role: Ana Pires" }), "viewer");
    expect(await screen.findByText("Ana Pires is now Viewer.")).toBeInTheDocument();
    expect(w.blocked).toEqual([]);
    expect(w.writes.length).toBeGreaterThan(0);
    w.stop();
  });
});
