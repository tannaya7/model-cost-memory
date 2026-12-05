import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { fireEvent, screen } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";
import { renderWithProviders } from "../../../test/render";

const mode = vi.hoisted(() => ({ value: "per_use" as "per_use" | "subscription" | "both" }));
vi.mock("../../projects/hooks/useBillingMode", () => ({
  useBillingMode: () => ({ mode: mode.value, canEdit: true, ready: true }),
}));

import { ConnectGuide } from "./ConnectGuide";
import { FlatPlanCard } from "./FlatPlanCard";

const server = setupServer();
beforeAll(() => server.listen());
afterEach(() => {
  server.resetHandlers();
  mode.value = "per_use";
});
afterAll(() => server.close());

const status = (body: { first_event_at: string | null; last_event_at: string | null }) =>
  server.use(http.get("*/v1/otlp/status", () => HttpResponse.json(body)));

describe("the flat-plan card", () => {
  it("shows the exact command, the restart note and what it gives and does not give", async () => {
    status({ first_event_at: null, last_event_at: null });
    renderWithProviders(<FlatPlanCard />);
    expect(screen.getByLabelText("Connect command").textContent).toBe(`npx tokenheron connect claude-code --api-url ${window.location.origin} --api-key YOUR_PROJECT_KEY`);
    expect(screen.getByText(/Restart Claude Code and send it one message/)).toBeInTheDocument();
    expect(screen.getByText(/Tokens, the model, cache use and timing/)).toBeInTheDocument();
    expect(screen.getByText(/enter your plan fee in Settings/)).toBeInTheDocument();
    expect(screen.getByText(/Whether an answer was correct/)).toBeInTheDocument();
  });

  it("switches to Gemini CLI: its command, the honest note, and the same status line", async () => {
    status({ first_event_at: null, last_event_at: null });
    renderWithProviders(<FlatPlanCard />);
    expect(screen.queryByTestId("gemini-note")).toBeNull();
    fireEvent.click(screen.getByRole("tab", { name: "Gemini CLI" }));
    expect(screen.getByLabelText("Connect command").textContent).toBe(`npx tokenheron connect gemini-cli --api-url ${window.location.origin} --api-key YOUR_PROJECT_KEY`);
    expect(screen.getByLabelText("Connect command with Python").textContent).toContain("python -m tokenheron connect gemini-cli");
    expect(screen.getByTestId("gemini-note").textContent).toBe("This switches Gemini CLI's prompt logging off and does not keep your email. Gemini CLI's telemetry has not been tried on a real install yet.");
    expect(screen.queryByRole("tab", { name: /Codex/ })).toBeNull();
    expect(await screen.findByText("Waiting for the first event…")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("tab", { name: "Claude Code" }));
    expect(screen.getByLabelText("Connect command").textContent).toContain("npx tokenheron connect claude-code");
  });

  it("waits for the first event, then says when the last one came", async () => {
    status({ first_event_at: null, last_event_at: null });
    const first = renderWithProviders(<FlatPlanCard />);
    expect(await screen.findByText("Waiting for the first event…")).toBeInTheDocument();
    first.unmount();
    const iso = new Date(Date.now() - 5 * 60_000).toISOString();
    status({ first_event_at: iso, last_event_at: iso });
    renderWithProviders(<FlatPlanCard />);
    expect(await screen.findByText("Connected, last event 5 min ago")).toBeInTheDocument();
  });

  it("is in the connect guide only for a subscription or both, never for pay per use", async () => {
    status({ first_event_at: null, last_event_at: null });
    const a = renderWithProviders(<ConnectGuide tasks={[]} />);
    expect(screen.queryByTestId("flat-plan-card")).toBeNull();
    a.unmount();
    for (const m of ["subscription", "both"] as const) {
      mode.value = m;
      const r = renderWithProviders(<ConnectGuide tasks={[]} />);
      expect(screen.getByTestId("flat-plan-card")).toBeInTheDocument();
      r.unmount();
    }
  });
});

describe("the one line to paste", () => {
  it("has the address and the key already in it, with the key hidden until shown, and says where to type it", async () => {
    status({ first_event_at: null, last_event_at: null });
    renderWithProviders(<FlatPlanCard apiUrl="https://mcm.example.com" apiKey="th_live_SECRETSECRETSECRET" />);
    const line = () => screen.getByLabelText("Connect command").textContent ?? "";
    expect(line()).toContain("--api-url https://mcm.example.com");
    expect(line()).toContain("--api-key th_live_");
    expect(line()).not.toContain("SECRETSECRET"); // hidden by default
    fireEvent.click(screen.getByRole("button", { name: "Show key" }));
    expect(line()).toBe("npx tokenheron connect claude-code --api-url https://mcm.example.com --api-key th_live_SECRETSECRETSECRET");
    expect(screen.getByText(/On a Mac open Terminal. On Windows open PowerShell/)).toBeInTheDocument();
    expect(screen.getByText(/Any folder is fine/)).toBeInTheDocument();
  });

  it("tells how to disconnect, and that the Claude and ChatGPT websites cannot be recorded", async () => {
    status({ first_event_at: null, last_event_at: null });
    renderWithProviders(<FlatPlanCard />);
    expect(screen.getByLabelText("Disconnect command").textContent).toBe("npx tokenheron connect claude-code --undo");
    expect(screen.getByText(/puts your Claude Code settings back exactly as they were/i)).toBeInTheDocument();
    expect(screen.getByText(/does not work for the Claude or ChatGPT chat websites and apps/)).toBeInTheDocument();
  });
});
