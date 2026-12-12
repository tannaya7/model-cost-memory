import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { stubApi } from "../../test/api";
import { WithProject } from "../../app/project";
import { EvidenceTab, QualityTab, SpendTab } from "./Tabs";

afterEach(() => vi.unstubAllGlobals());

function show(el: React.ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter><WithProject id="acme">{el}</WithProject></MemoryRouter>
    </QueryClientProvider>,
  );
}

const day = (over: Record<string, unknown> = {}) => ({
  day: new Date().toISOString().slice(0, 10), model: "gemini-3.5-flash-lite", runs: 3, passed: 3, failed: 0, unknown: 0, spend_usd: 0.02,
  tokens_in: 300, tokens_out: 90, cache_read_tokens: 0, cache_write_tokens: 0, ...over,
});
const emptyInsights = { job: "writing-prompts", days: 30, by_input_size: [], by_prompt_version: [] };

describe("task tabs say why they are empty and what to do next", () => {
  it("Correct answers with no checked calls explains the cause and the next step", async () => {
    stubApi({ "/v1/insights/daily": [] });
    show(<QualityTab job="writing-prompts" rec={null} />);
    expect(await screen.findByText(/No checked answers in the last 90 days/)).toBeInTheDocument();
    expect(screen.getByText(/can only count calls that were checked/)).toBeInTheDocument();
    expect(screen.getByText(/Do this: open the AI calls tab/)).toBeInTheDocument();
  });

  it("Correct answers shows a plain message and a retry when the data cannot be loaded", async () => {
    stubApi({ "/v1/insights/daily": new Response(JSON.stringify({ detail: "boom" }), { status: 500, headers: { "content-type": "application/json" } }) });
    show(<QualityTab job="writing-prompts" rec={null} />);
    expect(await screen.findByRole("button", { name: /try again|retry/i })).toBeInTheDocument();
    await userEvent.setup().click(screen.getByRole("button", { name: /try again|retry/i }));
  });

  it("Spend with no calls explains where the figure comes from and what to check", async () => {
    stubApi({ "/v1/insights/daily": [], "/v1/projects/acme": { project_id: "acme", billing_mode: "per_use" } });
    show(<SpendTab job="writing-prompts" />);
    expect(await screen.findByText("No spend recorded in the last 60 days")).toBeInTheDocument();
    expect(screen.getByText(/Do this: open the AI calls tab/)).toBeInTheDocument();
  });

  it("Spend with data shows the chart title, not the empty message", async () => {
    stubApi({ "/v1/insights/daily": [day()], "/v1/projects/acme": { project_id: "acme", billing_mode: "per_use" } });
    show(<SpendTab job="writing-prompts" />);
    expect(await screen.findByText("What this AI task costs, per day")).toBeInTheDocument();
    expect(screen.queryByText(/No spend recorded/)).toBeNull();
  });

  it("Checked answers with nothing checked in the period says why and offers a longer period or a check", async () => {
    stubApi({ "/v1/insights/job": emptyInsights, "/v1/jobs/writing-prompts/insights": emptyInsights, "/v1/insights": emptyInsights });
    show(<EvidenceTab job="writing-prompts" rec={null} />);
    expect(await screen.findByText(/Nothing to break down yet: no checked answers in this period/)).toBeInTheDocument();
    expect(screen.getByText(/pick a longer period above/)).toBeInTheDocument();
  });
});
