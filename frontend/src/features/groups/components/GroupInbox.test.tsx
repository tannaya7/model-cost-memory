import { afterEach, describe, expect, it, vi } from "vitest";
import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderWithProviders } from "../../../test/render";
import { stubApi } from "../../../test/api";
import { GroupInbox } from "./GroupInbox";

afterEach(() => vi.unstubAllGlobals());

const group = { group_id: "g1", call_site: "app/reply.py:42", model: "gpt-4o-mini", run_count: 118, first_seen: "2026-11-01T10:00:00Z", last_seen: "2026-11-02T10:00:00Z", status: "candidate", job: null, sample_preview: "Summarise this email" };
const job = { job_id: "j1", name: "invoice-extract", description: null, check_kind: "ANSWER_KEY", check_config: {}, retest_consent: false, run_count: 12 };
const named = { job: { ...job, name: "read-invoices" }, routed_runs: 118, group: { ...group, status: "named" } };

describe("the inbox of new groups", () => {
  it("renders nothing when there are no groups", async () => {
    const calls = stubApi({ "/v1/groups": { items: [] } });
    const { container } = renderWithProviders(<GroupInbox />);
    await waitFor(() => expect(calls.some((c) => c.includes("/v1/groups?status=candidate"))).toBe(true));
    await waitFor(() => expect(container.querySelector("#new-groups")).toBeNull());
  });

  it("shows the count, the model and the example of each group", async () => {
    stubApi({ "/v1/groups": { items: [group] } });
    renderWithProviders(<GroupInbox />);
    expect(await screen.findByRole("heading", { name: "New groups of AI calls" })).toBeInTheDocument();
    expect(screen.getByText(/do not belong to an AI task yet/)).toBeInTheDocument();
    expect(screen.getByText("app/reply.py:42")).toBeInTheDocument();
    expect(screen.getByText("gpt-4o-mini")).toBeInTheDocument();
    expect(screen.getByText(/118 calls/)).toBeInTheDocument();
    expect(screen.getByText(/Summarise this email/)).toBeInTheDocument();
    for (const name of ["Name this task", "Add to an existing task", "Ignore"]) expect(screen.getByRole("button", { name })).toBeInTheDocument();
  });

  it("says text is off when there is no example", async () => {
    stubApi({ "/v1/groups": { items: [{ ...group, sample_preview: null }] } });
    renderWithProviders(<GroupInbox />);
    expect(await screen.findByText("Text is off, so no example is shown")).toBeInTheDocument();
  });

  it("names a group: shows the code name, sends the name and tells what happened", async () => {
    const calls = stubApi({ "/v1/groups/g1/name": named, "/v1/groups": { items: [group] } });
    const user = userEvent.setup();
    renderWithProviders(<GroupInbox />);
    await user.click(await screen.findByRole("button", { name: "Name this task" }));
    const input = screen.getByLabelText(/Task name/);
    expect(input).toHaveFocus();
    await user.type(input, "Read invoices");
    expect(screen.getByText("read-invoices")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Save name" }));
    const notice = await screen.findByRole("status");
    expect(notice).toHaveTextContent("Named “Read invoices”. Future calls like these now go to it automatically. 118 earlier calls were added.");
    await waitFor(() => expect(notice).toHaveFocus());
    expect(calls).toContain("POST /v1/groups/g1/name");
    // The server wants the short code name, like POST /v1/jobs (it rejects names with spaces): not the plain words typed.
    const sent = (globalThis.fetch as unknown as { mock: { calls: [string, RequestInit][] } }).mock.calls.find(([u]) => u.endsWith("/v1/groups/g1/name"));
    expect(JSON.parse(String(sent?.[1].body))).toEqual({ name: "read-invoices", description: null });
  });

  it("asks for a name before it sends anything", async () => {
    const calls = stubApi({ "/v1/groups": { items: [group] } });
    const user = userEvent.setup();
    renderWithProviders(<GroupInbox />);
    await user.click(await screen.findByRole("button", { name: "Name this task" }));
    await user.click(screen.getByRole("button", { name: "Save name" }));
    expect(await screen.findByText("Give the task a name")).toBeInTheDocument();
    expect(calls.some((c) => c.startsWith("POST"))).toBe(false);
  });

  it("adds a group to an existing task", async () => {
    let body = "";
    stubApi({ "/v1/jobs": [job], "/v1/groups/g1/name": named, "/v1/groups": { items: [group] } });
    const base = globalThis.fetch;
    vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => { if (url.includes("/name")) body = String(init?.body); return base(url, init); }));
    const user = userEvent.setup();
    renderWithProviders(<GroupInbox />);
    await user.click(await screen.findByRole("button", { name: "Add to an existing task" }));
    const select = screen.getByLabelText("Which AI task do these calls belong to?");
    expect(screen.getByRole("button", { name: "Confirm" })).toBeDisabled();
    await user.selectOptions(select, await screen.findByRole("option", { name: "Invoice extract" }));
    await user.click(screen.getByRole("button", { name: "Confirm" }));
    expect(await screen.findByRole("status")).toHaveTextContent("Future calls like these now go to it automatically");
    expect(JSON.parse(body)).toEqual({ existing_job: "invoice-extract" });
  });

  it("ignoring needs a confirmation", async () => {
    const calls = stubApi({ "/v1/groups/g1/ignore": new Response(null, { status: 204 }), "/v1/groups": { items: [group] } });
    const user = userEvent.setup();
    renderWithProviders(<GroupInbox />);
    await user.click(await screen.findByRole("button", { name: "Ignore" }));
    expect(calls.some((c) => c.startsWith("POST"))).toBe(false);
    await user.click(screen.getByRole("button", { name: "Ignore this group" }));
    await waitFor(() => expect(calls).toContain("POST /v1/groups/g1/ignore"));
    expect(await screen.findByRole("status")).toHaveTextContent("Ignored");
  });
});
