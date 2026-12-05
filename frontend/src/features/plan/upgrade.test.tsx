import { afterEach, describe, expect, it, vi } from "vitest";
import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderWithProviders } from "../../test/render";
import { WithProject } from "../../app/project";
import { UpgradePanel } from "./UpgradePanel";
import { PlanNotice } from "./PlanNotice";
import { WaitingForPro } from "./WaitingForPro";

afterEach(() => vi.unstubAllGlobals());
const json = (b: unknown, status = 200) => new Response(JSON.stringify(b), { status, headers: { "content-type": "application/json" } });

describe("asking for Pro", () => {
  it("shows what Pro adds, asks once, then shows how to pay and how it ends, and can be cancelled", async () => {
    let status: "none" | "pending" = "none";
    const calls: string[] = [];
    vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
      const method = init?.method ?? "GET";
      calls.push(`${method} ${url}`);
      if (method === "POST") status = "pending";
      if (method === "DELETE") { status = "none"; return new Response(null, { status: 204 }); }
      return json({ status, requested_at: status === "pending" ? "2026-11-24T10:00:00Z" : null, instructions: "Pay by UPI, then reply to our email." });
    }));
    renderWithProviders(<UpgradePanel projectId="p1" />);
    expect(await screen.findByText(/Trials on new models/)).toBeInTheDocument();
    expect(screen.getByText(/Your plan fee in real dollars/)).toBeInTheDocument();
    await userEvent.click(await screen.findByRole("button", { name: "Ask for Pro" }));
    expect(await screen.findByText("Your request is in.")).toBeInTheDocument();
    expect(screen.getByTestId("pro-instructions")).toHaveTextContent("Pay by UPI, then reply to our email.");
    expect(screen.getByText(/switched to Pro by hand/)).toBeInTheDocument();
    expect(calls).toContain("POST /v1/projects/p1/plan-request");
    await userEvent.click(screen.getByRole("button", { name: "Cancel my request" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Ask for Pro" })).toBeInTheDocument());
  });
});

describe("the notice that the plan changed", () => {
  const view = () => renderWithProviders(<WithProject id="p1"><PlanNotice /></WithProject>);
  it("tells the owner once, and stops after Got it", async () => {
    let notice: "pro" | null = "pro";
    const deletes: string[] = [];
    vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
      if (init?.method === "DELETE") { deletes.push(url); notice = null; return new Response(null, { status: 204 }); }
      return json({ project_id: "p1", plan: "pro", plan_notice: notice });
    }));
    view();
    expect(await screen.findByText(/You are on Pro now/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Got it" }));
    await waitFor(() => expect(deletes).toEqual(["/v1/projects/p1/plan-notice"]));
    await waitFor(() => expect(screen.queryByText(/You are on Pro now/)).toBeNull());
  });
  it("shows nothing when there is no notice", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => json({ project_id: "p1", plan: "free", plan_notice: null })));
    view();
    await waitFor(() => expect(screen.queryByTestId("plan-notice")).toBeNull());
  });
});

describe("the owner's waiting list", () => {
  it("lists who asked, switches one to Pro, and is invisible to anyone who is not the owner", async () => {
    const patches: string[] = [];
    vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
      if (init?.method === "PATCH") { patches.push(url); return json({}); }
      return json([{ project_id: "p9", project_name: "Ana's app", requester_email: "ana@example.com", requested_at: "2026-11-24T10:00:00Z" }]);
    }));
    renderWithProviders(<WaitingForPro />);
    expect(await screen.findByText("Ana's app")).toBeInTheDocument();
    expect(screen.getByText(/ana@example.com/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Switch to Pro" }));
    await waitFor(() => expect(patches).toEqual(["/v1/projects/p9/plan"]));
  });
  it("shows nothing when the server says you are not the owner", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => json({ detail: "Only the server owner can see Pro requests" }, 403)));
    renderWithProviders(<WaitingForPro />);
    await waitFor(() => expect(screen.queryByTestId("waiting-for-pro")).toBeNull());
  });
});
