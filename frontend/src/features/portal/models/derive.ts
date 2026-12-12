import type { ModelMixRow, ModelShare } from "./types";

export type Measure = "calls" | "spend";
export const shareOf = (m: ModelShare, measure: Measure) => (measure === "calls" ? m.share_of_calls : m.share_of_cost);

/** Colours for the pieces of a bar. Each piece is also named in words next to it, so colour is never the only clue. */
export const PALETTE = ["#0687ab", "#3b4a7a", "#7cc7dc", "#a3acc2", "#d0d5e2"];

/** "Saves about $410 a month" inside a nudge: pull the dollars out so the card can show them as a heading. */
export function savingIn(nudge: string): { usd: number | null; text: string } {
  const m = nudge.match(/\s*Saves about \$([\d,]+) a month\.?/i);
  if (!m) return { usd: null, text: nudge };
  return { usd: Number(m[1].replace(/,/g, "")), text: nudge.replace(m[0], "").trim() };
}

/** The company-level mix is the plain average of the groups that show, each group counting the same. */
export function averageMix(rows: ModelMixRow[], measure: Measure): ModelShare[] {
  const shown = rows.filter((r) => r.status === "shown" && r.models.length);
  const sums = new Map<string, number>();
  for (const r of shown) for (const m of r.models) sums.set(m.model, (sums.get(m.model) ?? 0) + shareOf(m, measure) / shown.length);
  return [...sums].map(([model, v]) => ({ model, share_of_calls: v, share_of_cost: v })).sort((a, b) => b.share_of_calls - a.share_of_calls);
}

export const pctText = (share: number) => `${Math.round(share * 100)}%`;
