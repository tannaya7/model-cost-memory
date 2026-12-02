import type { MyUsage } from "./types";

export type MyTotals = { spend: number; calls: number; topModel: string | null; topShare: number | null };

/** Your own totals from your own daily series and model shares. Nothing about anyone else. */
export function totalsOf(u: MyUsage): MyTotals {
  const spend = u.series.reduce((a, p) => a + p.cost_usd, 0);
  const calls = u.series.reduce((a, p) => a + p.calls, 0);
  const top = [...u.models].sort((a, b) => b.share_of_calls - a.share_of_calls)[0];
  return { spend, calls, topModel: top?.model ?? null, topShare: top?.share_of_calls ?? null };
}

/** "You are close to your group's usual use": the server's coarse words, put in a sentence. */
export const bandOf = (u: MyUsage): string | null => (u.group_average_band && u.group_average_band.trim() ? u.group_average_band.trim() : null);
