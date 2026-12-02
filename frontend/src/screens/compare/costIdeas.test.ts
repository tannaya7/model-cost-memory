import { describe, expect, it } from "vitest";
import type { Model, Recommendation } from "../../shared/api/types";
import { costIdeas, IDEA_EVIDENCE, lightness } from "./costIdeas";

const m = (model: string, provider: string, pin: number, pout: number) => ({ model, provider, status: "ACTIVE", price_in_per_mtok: pin, price_out_per_mtok: pout }) as unknown as Model;
const catalog = [
  m("claude-opus-5-5", "anthropic", 15, 75),
  m("claude-sonnet-5-5", "anthropic", 3, 15),
  m("gemini-3.8-flash", "google", 0.3, 2.5),
  m("gpt-6-luna", "openai", 0.2, 1),
  m("claude-opus-4-8", "anthropic", 15, 75),
];
const rec = { models: [{ model: "claude-opus-5-5", mean_cost_usd: 0.05 }], current: { model: "claude-opus-5-5" } } as unknown as Recommendation;
const light = { runs: 100, tokensIn: 100 * 1200, tokensOut: 100 * 300, cacheRead: 0 };
const run = (over: Partial<Parameters<typeof costIdeas>[0]> = {}) => costIdeas({ rec, catalog, shape: light, runsPerMonth: 3000, current: "claude-opus-5-5", ...over });

describe("costIdeas", () => {
  it("suggests lighter models of other providers as untested cost ideas, cheapest per provider first", () => {
    const r = run();
    expect(r.none).toBeNull();
    expect(r.ideas.map((i) => i.model)).toEqual(["gpt-6-luna", "gemini-3.8-flash", "claude-sonnet-5-5"]);
    const flash = r.ideas.find((i) => i.model === "gemini-3.8-flash")!;
    expect(flash.provider).toBe("google");
    // 1200 in, 300 out per call at list price, 3000 calls: 15 vs 0.3 per million in, 75 vs 2.5 out
    expect(flash.currentMonthlyUsd).toBeCloseTo(((1200 * 15 + 300 * 75) / 1e6) * 3000, 4);
    expect(flash.monthlySavingUsd).toBeGreaterThan(100);
    expect(flash.reasons.join(" ")).toMatch(/lighter class than Claude Opus/);
    expect(IDEA_EVIDENCE).toMatch(/Not tested on your work yet/);
  });

  it("never suggests a model of the same or a heavier class, or one the task already ran", () => {
    const withRun = { ...rec, models: [...rec.models, { model: "claude-sonnet-5-5", mean_cost_usd: 0.01 }] } as unknown as Recommendation;
    const r = run({ rec: withRun });
    expect(r.ideas.map((i) => i.model)).not.toContain("claude-sonnet-5-5");
    expect(r.ideas.map((i) => i.model)).not.toContain("claude-opus-4-8");
  });

  it("stays quiet when calls look heavy, and says why", () => {
    const r = run({ shape: { runs: 10, tokensIn: 10 * 40_000, tokensOut: 10 * 4_000, cacheRead: 0 } });
    expect(r.ideas).toEqual([]);
    expect(r.none).toMatch(/heavy side/);
  });

  it("stays quiet without token counts or for an unknown model", () => {
    expect(run({ shape: { runs: 0, tokensIn: 0, tokensOut: 0, cacheRead: 0 } }).none).toMatch(/No token counts/);
    expect(run({ current: "mystery-1" }).none).toMatch(/size class/);
  });

  it("respects the provider filter and warns about cached input", () => {
    const r = run({ providers: ["google"], shape: { ...light, cacheRead: 100 * 3000 } });
    expect(r.ideas.map((i) => i.provider)).toEqual(["google"]);
    expect(r.ideas[0].reasons.join(" ")).toMatch(/read from the cache/);
  });

  it("measures lightness from averages", () => {
    expect(lightness(light)?.light).toBe(true);
    expect(lightness({ ...light, tokensOut: 100 * 5000 })?.light).toBe(false);
  });
});
