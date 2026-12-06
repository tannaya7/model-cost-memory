import { afterEach, describe, expect, it, vi } from "vitest";
import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderWithProviders } from "../../test/render";
import { HeaviestCallsBody } from "./HeaviestCalls";
import { LatencyBody } from "./LatencyCard";
import { priceStatusText } from "../../features/runs/components/RunDetailPanel";

afterEach(() => vi.unstubAllGlobals());
const json = (b: unknown) => new Response(JSON.stringify(b), { status: 200, headers: { "content-type": "application/json" } });

const RUN = (id: string, job: string, tin: number, tout: number, cost: number | null) => ({
  run_id: id, job, job_id: "j", model: "acme-large", tokens_in: tin, tokens_out: tout, cost_usd: cost, created_at: "2026-11-20T10:00:00Z",
});

describe("biggest single calls", () => {
  it("asks the server for the biggest by tokens first, and again by cost when you switch", async () => {
    const urls: string[] = [];
    vi.stubGlobal("fetch", vi.fn(async (url: string) => {
      urls.push(url);
      if (url.startsWith("/v1/projects")) return json([]);
      return json({ items: [RUN("r1", "invoice-extract", 9000, 400, 0.31), RUN("r2", "receipt-scan", 100, 10, null)], next_cursor: null });
    }));
    renderWithProviders(<HeaviestCallsBody days={30} />);
    await screen.findByText("Invoice extract");
    const first = urls.find((u) => u.startsWith("/v1/runs"));
    expect(first).toContain("sort=tokens");
    expect(first).toContain("days=30");
    expect(screen.getByText("no price")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("tab", { name: "Cost" }));
    await waitFor(() => expect(urls.some((u) => u.includes("sort=cost"))).toBe(true));
  });
  it("says so when there are no calls", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => json({ items: [], next_cursor: null })));
    renderWithProviders(<HeaviestCallsBody days={7} />);
    expect(await screen.findByText(/No calls in the last 7 days/)).toBeInTheDocument();
  });
});

describe("time to answer", () => {
  it("shows the average and the slowest five in a hundred, per task and per model", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => json({
      days: 30,
      by_task: [{ name: "invoice-extract", calls: 3327, avg_ms: 1450, p95_ms: 3300 }],
      by_model: [{ name: "acme-mini", calls: 10, avg_ms: 640, p95_ms: 1500 }],
    })));
    renderWithProviders(<LatencyBody days={30} />);
    expect(await screen.findByText("Invoice extract")).toBeInTheDocument();
    expect(screen.getByText("1.5 s")).toBeInTheDocument();
    expect(screen.getByText("3.3 s")).toBeInTheDocument();
    expect(screen.getByText("640 ms")).toBeInTheDocument();
  });
});

describe("why a call has or has no price", () => {
  it("explains each status in plain words", () => {
    expect(priceStatusText("PRICED")).toMatch(/list price/);
    expect(priceStatusText("NO_USAGE")).toMatch(/no price/);
    expect(priceStatusText("UNPRICED_UNKNOWN_MODEL")).toMatch(/No price/);
    expect(priceStatusText(null)).toBeNull();
  });
});

import { whyBig } from "./HeaviestCalls";
describe("why a call is big", () => {
  const base = { tokens_in: 100, tokens_out: 100, cache_read_tokens: 0, cache_write_tokens: 0 };
  it("points at a long answer, thinking, cached input, uncached long input, or plain input", () => {
    expect(whyBig({ ...base, tokens_out: 5000 })).toMatch(/long answer/);
    expect(whyBig({ ...base, tokens_out: 5000, reasoning_tokens: 4000 })).toMatch(/thinking/);
    expect(whyBig({ ...base, tokens_in: 1000, cache_read_tokens: 30000 })).toMatch(/cache/);
    expect(whyBig({ ...base, tokens_in: 40000 })).toMatch(/none of it reused/);
    expect(whyBig({ ...base, tokens_in: 5000 })).toMatch(/Mostly input/);
    expect(whyBig({ tokens_in: 0, tokens_out: 0, cache_read_tokens: 0, cache_write_tokens: 0 })).toMatch(/No token counts/);
  });
});

import { WithProject } from "../../app/project";
import { ClearTextControl } from "../../features/runs/components/RunDetailPanel";

describe("removing one call's text", () => {
  function setup(projects: unknown[] = []) {
    const posts: string[] = [];
    vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
      if (init?.method === "POST") { posts.push(url); return new Response(null, { status: 204 }); }
      return json(projects);
    }));
    return posts;
  }
  const view = (hasText = true) => renderWithProviders(<WithProject id="p1"><ClearTextControl runId="r1" hasText={hasText} /></WithProject>);

  it("asks first, then removes the text of that call in that project", async () => {
    const posts = setup();
    view();
    await userEvent.click(await screen.findByRole("button", { name: "Remove this call's text" }));
    expect(screen.getByText(/cannot be brought back/)).toBeInTheDocument();
    expect(posts).toEqual([]);  // nothing happens before the person confirms
    await userEvent.click(screen.getByRole("button", { name: "Remove the text" }));
    await waitFor(() => expect(posts).toEqual(["/v1/projects/p1/runs/r1/clear-text"]));
  });
  it("is not offered when there is no text left, or to someone who only reads", async () => {
    setup();
    view(false);
    expect(screen.queryByRole("button", { name: "Remove this call's text" })).toBeNull();
  });
  it("is left out for a viewer in a company project", async () => {
    setup([{ project_id: "p1", role: "viewer" }]);
    view();
    await waitFor(() => expect(screen.queryByRole("button", { name: "Remove this call's text" })).toBeNull());
  });
});
