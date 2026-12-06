import { afterEach, describe, expect, it, vi } from "vitest";
import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";
import { renderWithProviders } from "../../../test/render";
import { WithProject } from "../../../app/project";
import { DeleteTaskCard } from "./DeleteTaskCard";

afterEach(() => vi.unstubAllGlobals());
const json = (b: unknown, status = 200) => new Response(JSON.stringify(b), { status, headers: { "content-type": "application/json" } });

function view(projects: unknown[] = []) {
  const calls: Array<{ method: string; url: string }> = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    calls.push({ method, url });
    if (method === "DELETE") return json({ calls_deleted: 12, groups_released: 1 });
    return json(projects);
  }));
  renderWithProviders(
    <WithProject id="p1" slug="shop">
      <Routes>
        <Route path="/" element={<DeleteTaskCard jobName="read-invoices" />} />
        <Route path="*" element={<p>the task list</p>} />
      </Routes>
    </WithProject>,
  );
  return calls;
}

describe("deleting one AI task", () => {
  it("explains what goes, needs the name typed, then deletes that task only and leaves for the task list", async () => {
    const calls = view();
    expect(screen.getByText(/every call recorded under it/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /Delete this AI task/ }));
    const confirm = screen.getByRole("button", { name: "Delete the AI task and its calls" });
    expect(confirm).toBeDisabled();
    await userEvent.type(screen.getByLabelText(/Type read-invoices to confirm/), "read-invoice");
    expect(confirm).toBeDisabled(); // one letter short is not enough
    await userEvent.type(screen.getByLabelText(/Type read-invoices to confirm/), "s");
    await userEvent.click(confirm);
    await waitFor(() => expect(calls.some((c) => c.method === "DELETE" && c.url === "/v1/projects/p1/jobs/read-invoices?confirm=read-invoices")).toBe(true));
    expect(await screen.findByText("the task list")).toBeInTheDocument();
  });
  it("can be cancelled, and nothing is sent", async () => {
    const calls = view();
    await userEvent.click(screen.getByRole("button", { name: /Delete this AI task/ }));
    await userEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.getByRole("button", { name: /Delete this AI task/ })).toBeInTheDocument();
    expect(calls.filter((c) => c.method === "DELETE")).toEqual([]);
  });
  it("is left out for someone who only reads", async () => {
    view([{ project_id: "p1", role: "viewer" }]);
    await waitFor(() => expect(screen.queryByTestId("delete-task")).toBeNull());
  });
});
