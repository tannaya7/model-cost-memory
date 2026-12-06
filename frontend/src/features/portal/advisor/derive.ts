/** Small pure helpers for the Plan advisor: money in whole dollars, ranges in words, and "which plan does each group have now". */
import { ADVISOR } from "../copy";
import type { AccountOut, AdvisorRow, PlanRow } from "./types";

/** Whole dollars with a thousands comma ("$2,277"). Fees with cents keep them ("$12.50"). */
export function money(n: number): string {
  const sign = n < 0 ? "-" : "";
  const abs = Math.abs(n);
  const whole = Number.isInteger(abs) || abs >= 100 ? Math.round(abs).toLocaleString("en") : abs.toFixed(2);
  return `${sign}$${whole}`;
}

/** The saving as words and a range: "Saves about $960 a month. Between $800 and $1,040." Never one bare number.
 *  `delta` is today's cost minus the new cost; `low` and `high` are the ends of the saving. */
export function savingWords(delta: number, low: number | null, high: number | null): { headline: string; range: string | null; kind: "saves" | "costs" | "same" } {
  if (Math.round(delta) === 0 && (low === null || Math.round(low) === 0) && (high === null || Math.round(high) === 0)) return { headline: ADVISOR.noChange, range: null, kind: "same" };
  if (delta >= 0) {
    return { headline: ADVISOR.saves(money(delta)), range: low === null || high === null ? null : ADVISOR.between(money(Math.min(low, high)), money(Math.max(low, high))), kind: "saves" };
  }
  const ends = low === null || high === null ? null : [-low, -high].sort((a, b) => a - b);
  return { headline: ADVISOR.costs(money(-delta)), range: ends ? ADVISOR.moreBetween(money(ends[0]), money(ends[1])) : null, kind: "costs" };
}

export type GroupPlan = { accountId: string; planId: string | null; planName: string | null; seats: number | null; fee: number | null; typed: boolean };

/** What each group has on record now: the first live account whose seats sit in the group. */
export function plansByGroup(accounts: AccountOut[], plans: PlanRow[]): Map<string, GroupPlan> {
  const out = new Map<string, GroupPlan>();
  for (const a of accounts) {
    if (a.archived) continue;
    const plan = plans.find((p) => p.plan_id === a.plan_id) ?? null;
    const fee = a.fee_usd_month_override ?? plan?.fee_usd_month ?? null;
    const live = a.seat_groups.filter((s) => s.effective_to === null);
    const per = new Map<string, number>();
    for (const s of live) per.set(s.group_id, (per.get(s.group_id) ?? 0) + s.seats);
    if (!live.length && a.home_group_id) per.set(a.home_group_id, a.seats ?? 0);
    for (const [groupId, seats] of per) {
      if (!out.has(groupId)) out.set(groupId, { accountId: a.account_id, planId: a.plan_id, planName: plan?.name ?? null, seats, fee, typed: a.fee_usd_month_override !== null });
    }
  }
  return out;
}

/** The company roll-up from the rows: groups that show advice and are not marked Low confidence. */
export function rollUp(rows: AdvisorRow[]) {
  const shown = rows.filter((r) => r.status === "shown" && r.cost_now_usd !== null);
  const counted = shown.filter((r) => r.confidence !== "low");
  const sum = (list: AdvisorRow[], pick: (r: AdvisorRow) => number | null) => list.reduce((a, r) => a + (pick(r) ?? 0), 0);
  return {
    today: sum(shown, (r) => r.cost_now_usd),
    advised: sum(shown, (r) => r.cost_then_usd ?? r.cost_now_usd),
    base: sum(counted, (r) => r.saving_base_usd),
    low: sum(counted, (r) => r.saving_low_usd),
    high: sum(counted, (r) => r.saving_high_usd),
    hasAny: shown.length > 0,
  };
}

export const isGrowthLine = (s: string) => /^if use grows/i.test(s);
