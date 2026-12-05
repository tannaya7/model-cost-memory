/** "Cost-only ideas": models of ANY provider that sit in a lower size class than the one this task pays for and would
 * cost clearly less at list prices, offered only when the task's own calls look light. Pure: no fetching, no rendering.
 *
 * This is never proof. Nothing here has been checked on the user's work, so every idea carries the same honest label
 * and points to a trial. The quality evidence rule (a model is "proven" only from the user's own checked answers) lives in
 * suggest.ts and the server; this file never says a model is good enough, never ranks quality and never says "switch". */
import type { Model, Recommendation } from "../../shared/api/types";
import { entryFor } from "./profile/modelCatalog";
import { estimateRunCost, sameFamily, untestedModels } from "./suggest";

/** A task looks light when a typical call is short both ways. Rough rules of thumb, shown to the user as such. */
export const LIGHT_MAX_IN = 8_000;
export const LIGHT_MAX_OUT = 1_500;
/** An idea must cost at least this much less than today (at list prices) to be worth showing. */
export const MIN_SAVING_SHARE = 0.2;
export const MAX_IDEAS = 3;
export const IDEA_LABEL = "Cost-only idea";
export const IDEA_EVIDENCE = "Based on cost and how light your calls are. Not tested on your work yet.";

export interface CallShape {
  runs: number;
  tokensIn: number;
  tokensOut: number;
  cacheRead: number;
}

export interface CostIdea {
  model: string;
  provider: string;
  monthlyCostUsd: number;
  currentMonthlyUsd: number;
  monthlySavingUsd: number;
  savingShare: number;
  reasons: string[];
}

export interface CostIdeas {
  ideas: CostIdea[];
  /** Why there are none, in plain words; null when ideas exist. */
  none: string | null;
}

export function lightness(shape: CallShape): { light: boolean; avgIn: number; avgOut: number; cacheShare: number | null } | null {
  if (shape.runs <= 0 || shape.tokensIn + shape.tokensOut <= 0) return null;
  const avgIn = shape.tokensIn / shape.runs;
  const avgOut = shape.tokensOut / shape.runs;
  const read = shape.cacheRead + shape.tokensIn;
  return { light: avgIn <= LIGHT_MAX_IN && avgOut <= LIGHT_MAX_OUT, avgIn, avgOut, cacheShare: read > 0 ? shape.cacheRead / read : null };
}

const round = (n: number) => Math.round(n).toLocaleString("en");

export function costIdeas(input: {
  rec: Recommendation;
  catalog: Model[];
  shape: CallShape;
  /** Runs a month at the chosen volume. */
  runsPerMonth: number;
  /** The model the task pays for now (most used). */
  current: string | null;
  providers?: string[];
}): CostIdeas {
  const { rec, catalog, shape, runsPerMonth, current } = input;
  const look = lightness(shape);
  if (!current || !look) return { ideas: [], none: "No token counts for this task yet, so there is nothing to base an idea on." };
  const now = entryFor(current);
  if (!now) return { ideas: [], none: "We do not know this model's size class, so we do not suggest a cheaper one." };
  const lightText = `A typical call here is about ${round(look.avgIn)} tokens in and ${round(look.avgOut)} out.`;
  if (!look.light) return { ideas: [], none: `${lightText} That is on the heavy side, so we do not suggest a lighter model on cost alone.` };
  if (now.tier === 0) return { ideas: [], none: "You already use a model from the lightest class." };

  const tokens = { in: look.avgIn, out: look.avgOut };
  const nowModel = catalog.find((m) => sameFamily(m.model, current));
  const measured = rec.models.find((m) => sameFamily(m.model, current))?.mean_cost_usd ?? null;
  const perRunNow = (nowModel ? estimateRunCost(nowModel, tokens) : null) ?? measured;
  if (perRunNow == null || perRunNow <= 0) return { ideas: [], none: "No list price for the model in use, so a saving cannot be estimated." };
  const currentMonthly = perRunNow * runsPerMonth;

  const picked = untestedModels(rec, catalog)
    .filter((m) => !input.providers?.length || input.providers.includes(m.provider))
    .map((m) => ({ m, tier: entryFor(m.model)?.tier, cost: estimateRunCost(m, tokens) }))
    .filter((c): c is { m: Model; tier: 0 | 1 | 2; cost: number } => c.tier !== undefined && c.tier < now.tier && c.cost != null)
    .map((c) => ({ ...c, monthly: c.cost * runsPerMonth }))
    .filter((c) => c.monthly <= currentMonthly * (1 - MIN_SAVING_SHARE))
    .sort((a, b) => a.monthly - b.monthly);
  // The cheapest of each provider first, so other providers are visible; then fill up with the next cheapest.
  const seen = new Set<string>();
  const firsts = picked.filter((c) => {
    if (seen.has(c.m.provider)) return false;
    seen.add(c.m.provider);
    return true;
  });
  const chosen = [...firsts, ...picked.filter((c) => !firsts.includes(c))].slice(0, MAX_IDEAS);

  const ideas = chosen.map((c): CostIdea => {
    const e = entryFor(c.m.model);
    const share = 1 - c.monthly / currentMonthly;
    const reasons = [
      `${lightText} Calls this short rarely need the largest class of model.`,
      `${e?.name ?? c.m.model} is in a lighter class than ${now.name}, and costs about ${Math.round(share * 100)}% less at list prices for the same text.`,
    ];
    if (look.cacheShare !== null && look.cacheShare >= 0.3) {
      reasons.push(`${Math.round(look.cacheShare * 100)}% of your input is read from the cache, which these estimates do not count, so real savings may be smaller.`);
    }
    if (e?.providerSays) reasons.push(`${e.provider} says it is for: "${e.providerSays}".`);
    return { model: c.m.model, provider: c.m.provider, monthlyCostUsd: c.monthly, currentMonthlyUsd: currentMonthly, monthlySavingUsd: currentMonthly - c.monthly, savingShare: share, reasons };
  });
  return { ideas, none: ideas.length ? null : "No lighter model is clearly cheaper at list prices for your calls." };
}
