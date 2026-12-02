import { afterAll, afterEach, beforeAll, describe, expect, it } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { configure } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { setupServer } from "msw/node";
import { http, HttpResponse } from "msw";
import { portalHandlers } from "../../../mocks/portal";
import JoinCompany from "../../../screens/JoinCompany";
import { renderIn, stubClipboard } from "../testing/render3d";
import { JoinCodeEntry, looksLikeJoinCode } from "./JoinCodeEntry";
import { csvCell } from "./clipboard";
import { SetupLine } from "./SetupLine";

configure({ asyncUtilTimeout: 8000 }); // a busy computer can be slow to answer
const server = setupServer(
  http.get("*/v1/me", () => HttpResponse.json({ user_id: "u", email: "ana@example.com", name: "Ana" })),
  http.post("*/v1/invites/accept", () => HttpResponse.json({ kind: "company", org_id: "northwind", name: "Northwind Labs", role: "member", project_count: 0, member_count: 3 })),
  ...portalHandlers,
);
beforeAll(() => server.listen());
afterEach(() => server.resetHandlers());
afterAll(() => server.close());

function renderJoin(token: string) {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={[`/join/${token}`]}><Routes><Route path="/join/:token" element={<JoinCompany />} /></Routes></MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("the setup line card", () => {
  it("shows the line, an OS toggle that changes the words, what it does, how to undo it and the Python line", async () => {
    const user = userEvent.setup();
    renderIn(<SetupLine command="npx tokenheron join ACME-4F7K-92QX" initialOs="mac" />);
    expect(screen.getByTestId("setup-line")).toHaveTextContent("npx tokenheron join ACME-4F7K-92QX");
    expect(screen.getByTestId("open-terminal")).toHaveTextContent("Open Terminal");
    await user.click(screen.getByRole("tab", { name: "Windows" }));
    expect(screen.getByTestId("open-terminal")).toHaveTextContent("Open PowerShell");
    expect(screen.getByText("What it does")).toBeInTheDocument();
    expect(screen.getByText(/never reads your code/)).toBeInTheDocument();
    expect(screen.getByTestId("undo-line")).toHaveTextContent("npx tokenheron undo");
    expect(screen.getByTestId("python-line")).toHaveTextContent("python -m tokenheron join ACME-4F7K-92QX");
    for (const n of ["The setup line to paste in a terminal", "Copy line", "Kind of computer", "To undo it", "Use Python instead"]) expect(screen.getByRole("button", { name: `What does this mean? ${n}` })).toBeInTheDocument();
  });
  it("copies the line and says so", async () => {
    const user = userEvent.setup();
    renderIn(<SetupLine command="npx tokenheron join X-1" />);
    const copied = stubClipboard("ok");
    await user.click(screen.getByRole("button", { name: "Copy line" }));
    expect(await screen.findByText("Line copied.")).toBeInTheDocument();
    expect(copied).toEqual(["npx tokenheron join X-1"]);
  });
  it("catches a refused copy: says so honestly and selects the line", async () => {
    const user = userEvent.setup();
    renderIn(<SetupLine command="npx tokenheron join X-1" />);
    stubClipboard("refuse");
    await user.click(screen.getByRole("button", { name: "Copy line" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Your browser would not let us copy. The line is selected");
    expect(screen.queryByText("Line copied.")).toBeNull();
    expect(window.getSelection()?.toString()).toContain("npx tokenheron join X-1");
  });
  it("the ready-to-send message also falls back to showing the text", async () => {
    const user = userEvent.setup();
    renderIn(<SetupLine command="npx tokenheron join X-1" />);
    stubClipboard("refuse");
    await user.click(screen.getByRole("button", { name: "Copy a ready-to-send message" }));
    expect(((await screen.findByRole("textbox", { name: "Copy a ready-to-send message" })) as HTMLTextAreaElement).value).toContain("It never reads what you type.");
  });
});

describe("join code entry", () => {
  it("knows a join code when it sees one", () => {
    expect(looksLikeJoinCode("ACME-4F7K-92QX")).toBe(true);
    expect(looksLikeJoinCode("nothing-like-it-at-all")).toBe(false);
  });
  it("turns a typed code into the exact line, and explains a bad code", async () => {
    const user = userEvent.setup();
    renderIn(<JoinCodeEntry />);
    await user.type(screen.getByLabelText("Join code"), "nope");
    await user.click(screen.getByRole("button", { name: "Show my line" }));
    expect(screen.getByRole("alert")).toHaveTextContent("That does not look like a join code.");
    await user.clear(screen.getByLabelText("Join code"));
    await user.type(screen.getByLabelText("Join code"), "acme-4f7k-92qx");
    await user.click(screen.getByRole("button", { name: "Show my line" }));
    expect(screen.getByTestId("setup-line")).toHaveTextContent("npx tokenheron join ACME-4F7K-92QX");
  });
  it("never lets a spreadsheet run a cell as a formula", () => {
    expect(csvCell("=HYPERLINK(1)")).toBe("'=HYPERLINK(1)");
    expect(csvCell('a,"b"')).toBe('"a,""b"""');
  });
});

describe("the join page", () => {
  it.each([["used", "This link has already been used."], ["expired", "This link has expired. Ask your admin for a new one."], ["bad", "This link is not valid. Check that you copied all of it."]])("says what a %s link means before anyone presses Join", async (token, text) => {
    renderJoin(token);
    expect(await screen.findByText(text, {}, { timeout: 5000 })).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent(text);
    expect(screen.queryByRole("button", { name: "Join" })).toBeNull();
  });
  it("for a good link names the company and group and shows what the company can and cannot see, in plain words", async () => {
    renderJoin("good");
    expect(await screen.findByRole("heading", { name: "Join Northwind Labs" }, { timeout: 5000 })).toBeInTheDocument();
    expect(screen.getByText("You were invited to Design.")).toBeInTheDocument();
    const consent = screen.getByTestId("join-consent");
    expect(within(consent).getByText("What your company can see about you")).toBeInTheDocument();
    expect(consent).toHaveTextContent("Team totals, only when 5 or more people use AI together.");
    expect(consent).toHaveTextContent("What you type.");
    expect(consent).toHaveTextContent("Your own numbers.");
    expect(consent).toHaveTextContent("Joining does not start counting.");
    expect(consent).toHaveTextContent("Include my personal projects in team totals");
  });
  it("after Join shows the person's own code and line, with Go to my page", async () => {
    const user = userEvent.setup();
    renderJoin("good");
    await user.click(await screen.findByRole("button", { name: "Join" }));
    const card = await screen.findByTestId("join-code-card");
    expect(within(card).getByTestId("join-code-line")).toHaveTextContent("npx tokenheron join NRTH-4F7K-92QX");
    expect(within(card).getByRole("link", { name: "Go to my page" })).toHaveAttribute("href", "/company/northwind/me?connect=1");
  });
  it("a join code in the address shows the line, and nobody is asked to Join", async () => {
    renderJoin("ACME-4F7K-92QX");
    expect(await screen.findByTestId("setup-line")).toHaveTextContent("npx tokenheron join ACME-4F7K-92QX");
    expect(screen.queryByRole("button", { name: "Join" })).toBeNull();
  });
});
