import { afterEach, describe, expect, it, vi } from "vitest";
import { screen, within } from "@testing-library/react";
import { renderWithProviders } from "../../test/render";
import { stubApi } from "../../test/api";
import type { Job, Recommendation } from "../../shared/api/types";
import jobsSample from "../../mocks/jobs.sample.json";
import recSample from "../../mocks/recommendation.sample.json";
import modelsSample from "../../mocks/models.sample.json";
import { WithProject } from "../../app/project";
import Compare from "./Compare";

const mode = vi.hoisted(() => ({ value: "per_use" as "per_use" | "subscription" | "both" }));
vi.mock("../../features/projects/hooks/useBillingMode", () => ({
  useBillingMode: () => ({ mode: mode.value, canEdit: true, ready: true }),
}));
vi.mock("./profile/ProfileSuggestPanel", () => ({ ProfileSuggestPanel: ({ job }: { job: string | null }) => <div>profile panel for {job}</div> }));
vi.mock("./profile/Disclaimer", () => ({ SuggestionDisclaimer: ({ from, to }: { from: string; to: string }) => <p>disclaimer {from} to {to}</p> }));
vi.mock("./profile/modelLinks", () => ({ modelLink: () => ({ url: "https://example.com/m", label: "Read about it" }) }));

afterEach(() => {
  mode.value = "per_use";
  localStorage.clear();
  vi.unstubAllGlobals();
});

const jobs = jobsSample as unknown as Job[];
const rec = recSample as unknown as Recommendation;
const day = (n: number) => new Date(Date.now() - n * 86_400_000).toISOString().slice(0, 10);
const point = (n: number) => ({ day: day(n), job: "invoice-extract", model: rec.models[0].model, runs: 10, passed: 9, failed: 1, spend_usd: 1, tokens_in: 10_000, tokens_out: 2_000 });

describe("Compare", () => {
  it("states the evidence and suggests models for a checked job", async () => {
    stubApi({
      "/v1/jobs/invoice-extract/recommendation": rec,
      "/v1/jobs": jobs,
      "/v1/models": modelsSample,
      "/v1/insights/daily": [point(3), point(2), point(1)],
    });
    renderWithProviders(<WithProject id="acme"><Compare /></WithProject>);
    expect(await screen.findByText(/Based on 3 days of use: 30 AI calls/)).toBeInTheDocument();
    expect(screen.getByText("Not enough history yet")).toBeInTheDocument();
    expect(await screen.findByRole("heading", { name: "Suggestions" })).toBeInTheDocument();
    expect(screen.getAllByText(/disclaimer/).length).toBeGreaterThan(0);
  });

  it("shows the not-enough-answers message with progress when few answers are checked", async () => {
    const thin = { ...rec, evidence: { ...rec.evidence, n_runs: 10 } } as Recommendation;
    stubApi({
      "/v1/jobs/invoice-extract/recommendation": thin,
      "/v1/jobs": jobs,
      "/v1/models": modelsSample,
      "/v1/insights/daily": [point(3), point(2), point(1)],
    });
    renderWithProviders(<WithProject id="acme"><Compare /></WithProject>);
    const bar = await screen.findByRole("progressbar");
    expect(bar).toHaveAttribute("aria-valuenow", "10");
    expect(bar).toHaveAttribute("aria-valuemax", String(rec.rules.evidence_floor));
    expect(screen.getByText(/You have 10 so far/)).toBeInTheDocument();
  });

  it("explains an unchecked job and shows the profile panel instead of a quality comparison", async () => {
    const unchecked = [{ ...jobs[0], name: "free-text", check_kind: "LATE_LABEL" }];
    stubApi({
      "/v1/jobs/free-text/recommendation": new Response("{}", { status: 404 }),
      "/v1/jobs": unchecked,
      "/v1/models": modelsSample,
      "/v1/insights/daily": [],
    });
    renderWithProviders(<WithProject id="acme"><Compare /></WithProject>);
    expect(await screen.findByText(/no way to check answers, so we cannot compare quality/)).toBeInTheDocument();
    expect(screen.getByText("profile panel for free-text")).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Suggestions" })).not.toBeInTheDocument();
  });
  const routes = (extra: Record<string, unknown>) => ({
    "/v1/jobs/invoice-extract/recommendation": rec,
    "/v1/jobs": jobs,
    "/v1/models": modelsSample,
    "/v1/insights/daily": [point(3), point(2), point(1)],
    ...extra,
  });

  it("explains the missing per-token bill for a flat-plan project", async () => {
    mode.value = "subscription";
    stubApi(routes({}));
    renderWithProviders(<WithProject id="acme"><Compare /></WithProject>);
    expect(await screen.findByText("No per-token bill")).toBeInTheDocument();
    expect(screen.getByText(/Your plan charges a flat fee, so we only know token use and list price\./)).toBeInTheDocument();
  });

  it("says trials need your own model API key when none is saved, and not when one is", async () => {
    const limits = { monthly_cap_usd: 10, spent_this_month_usd: 0, cap_remaining_usd: 10, retest_allowed: true };
    stubApi(routes({ "/v1/retest/limits": { ...limits, provider_key: null } }));
    const a = renderWithProviders(<WithProject id="acme"><Compare /></WithProject>);
    expect(await screen.findByText("Trials need your own model API key.")).toBeInTheDocument();
    expect(screen.getByText("Add one in Settings, Provider key. Flat-plan logins cannot be re-run from here.")).toBeInTheDocument();
    a.unmount();
    stubApi(routes({ "/v1/retest/limits": { ...limits, provider_key: { provider: "openai", key_hint: "abcd" } } }));
    renderWithProviders(<WithProject id="acme"><Compare /></WithProject>);
    await screen.findByRole("heading", { name: "Suggestions" });
    expect(screen.queryByTestId("no-provider-key")).toBeNull();
  });
});

describe("Compare cost-only ideas", () => {
  const cat = (model: string, provider: string, i: number, o: number) => ({ ...modelsSample.items[0], model, model_version: model, provider, status: "ACTIVE", price_in_per_mtok: i, price_out_per_mtok: o });
  const catalog = { ...modelsSample, items: [cat("claude-opus-5-5", "anthropic", 15, 75), cat("gemini-3.8-flash", "google", 0.3, 2.5)] };
  const opusRec = { ...rec, current: { model: "claude-opus-5-5", model_version: "claude-opus-5-5" }, models: [{ ...rec.models[0], model: "claude-opus-5-5" }] } as unknown as Recommendation;
  const opusPoint = (n: number) => ({ ...point(n), model: "claude-opus-5-5", tokens_in: 12_000, tokens_out: 3_000, cache_read_tokens: 0 });
  const routes = (extra: Record<string, unknown> = {}) => ({
    "/v1/jobs/invoice-extract/recommendation": opusRec,
    "/v1/jobs": jobs,
    "/v1/models": catalog,
    "/v1/insights/daily": [opusPoint(3), opusPoint(2), opusPoint(1)],
    ...extra,
  });

  it("offers a cross-provider idea, labelled as untested, with a trial and the provider link", async () => {
    stubApi(routes());
    renderWithProviders(<WithProject id="acme"><Compare /></WithProject>);
    const box = await screen.findByTestId("cost-ideas");
    expect(within(box).getByText("Cost-only idea")).toBeInTheDocument();
    expect(within(box).getByText("gemini-3.8-flash")).toBeInTheDocument();
    expect(within(box).getByText("Your choice.")).toBeInTheDocument();
    expect(within(box).getByText("Not tested on your work yet")).toBeInTheDocument();
    expect(within(box).getByRole("link", { name: "Start a trial" })).toBeInTheDocument();
    expect(within(box).getByRole("link", { name: "Read about it" })).toHaveAttribute("href", "https://example.com/m");
  });
});
