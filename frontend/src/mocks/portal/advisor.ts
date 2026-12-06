/** Mock answers for the Plan advisor, accounts and plan catalog, shaped like the sample company "Northwind Labs".
 *  The numbers are the worked example from the plan: the company pays about $4,637 a month and could pay about $2,360,
 *  a saving of about $2,277 with a wide range. State lives in this file so Apply, saving an account and typing a price
 *  change what the next answer says. Magic company ids: "empty", "error", "forbidden", "slow". */
import { delay, http, HttpResponse } from "msw";
import type {
  AccountIn, AccountOut, AccountPatch, AdvisorOut, AdvisorRow, GroupPlanPut, PlanCatalogOut, PlanRow, ScenarioIn, ScenarioOut, WhatIfIn, WhatIfOut,
} from "../../features/portal/advisor/types";

const plan = (p: Partial<PlanRow> & Pick<PlanRow, "plan_id" | "name" | "fee_usd_month">): PlanRow => ({
  plan_key: p.plan_id, provider: "Anthropic", seat_kind: "individual", fee_note: null, allowance_source: "published",
  source_label: "list 2 Dec", source_url: null, as_of: "2026-12-02", label: "list 2 Dec", is_default: true, ...p,
});

export const PLANS: PlanRow[] = [
  plan({ plan_id: "p-pro", name: "Claude Pro", fee_usd_month: 20 }),
  plan({ plan_id: "p-max", name: "Claude Max", fee_usd_month: 100 }),
  plan({ plan_id: "p-team", name: "Claude Team standard seat", fee_usd_month: 25, seat_kind: "team_standard" }),
  plan({ plan_id: "p-teamprem", name: "Claude Team premium seat", fee_usd_month: 125, seat_kind: "team_premium" }),
  plan({ plan_id: "p-chatgpt", name: "ChatGPT Business", provider: "OpenAI", fee_usd_month: null, allowance_source: "unknown", source_label: null, as_of: null, label: null, fee_note: "We have not checked this price." }),
];
const planById = (id: string | null | undefined) => PLANS.find((p) => p.plan_id === id);

type G = { id: string; name: string; hidden: boolean; accountId: string | null; recommend: string | null; ratio: [number, number]; confidence: "high" | "medium" | "low"; extra: Record<string, number> };
const GROUPS: G[] = [
  { id: "g-product", name: "Product", hidden: false, accountId: "a-product", recommend: "p-pro", ratio: [0.833, 1.083], confidence: "medium", extra: {} },
  { id: "g-design", name: "Design", hidden: false, accountId: "a-design", recommend: "p-pro", ratio: [0.833, 1.083], confidence: "medium", extra: {} },
  { id: "g-eng", name: "Engineering", hidden: false, accountId: "a-eng", recommend: "p-max", ratio: [0.836, 1.123], confidence: "medium", extra: { "p-pro": 2437 } },
  { id: "g-sales", name: "Sales", hidden: false, accountId: "a-sales", recommend: null, ratio: [1, 1], confidence: "low", extra: {} },
  { id: "g-finance", name: "Finance", hidden: true, accountId: "a-finance", recommend: null, ratio: [1, 1], confidence: "low", extra: {} },
];

const freshAccounts = (): AccountOut[] => {
  const acc = (id: string, name: string, plan_id: string, seats: number, groupId: string, over: Partial<AccountOut> = {}): AccountOut => ({
    account_id: id, name, provider: planById(plan_id)?.provider ?? "Anthropic", kind: "seat_group", plan_id, seats, fee_usd_month_override: null,
    billing_cadence: "monthly", renewal_date: null, home_group_id: groupId, archived: false,
    seat_groups: [{ seat_group_id: `sg-${id}`, group_id: groupId, seats, effective_from: "2026-09-01", effective_to: null }], ...over,
  });
  return [
    acc("a-product", "Claude Max, Product", "p-max", 12, "g-product"),
    acc("a-design", "Claude Max, Design", "p-max", 6, "g-design"),
    acc("a-eng", "Claude Pro, Engineering", "p-pro", 20, "g-eng"),
    acc("a-sales", "ChatGPT Business, Sales", "p-chatgpt", 8, "g-sales"),
    acc("a-finance", "Claude Pro, Finance", "p-pro", 3, "g-finance"),
  ];
};

let accounts = freshAccounts();
let scenarios: ScenarioOut[] = [];
let counter = 0;
export function resetAdvisorMock() {
  accounts = freshAccounts();
  scenarios = [];
  counter = 0;
}

const feeOf = (planId: string | null, acc: AccountOut | undefined): number | null => acc?.fee_usd_month_override ?? planById(planId)?.fee_usd_month ?? null;
const accountOf = (g: G) => accounts.find((a) => a.account_id === g.accountId);
const seatsOf = (g: G) => accountOf(g)?.seats ?? 0;
/** Monthly cost of a group on a plan: seats times the fee, plus extra use paid on top. Null when the price is not known. */
function cost(g: G, planId: string | null, seats = seatsOf(g)): number | null {
  const fee = feeOf(planId, accountOf(g));
  return fee === null ? null : Math.round(seats * fee + (g.extra[planId ?? ""] ?? 0));
}
const money = (n: number) => `$${Math.round(n).toLocaleString("en")}`;

function adviceFor(g: G, now: number | null, then: number | null): string {
  const current = planById(accountOf(g)?.plan_id)?.name ?? "this plan";
  if (now === null) return "Keep this plan for now. We have not checked its price, so type what you pay to see a number.";
  const target = planById(g.recommend);
  if (!target || then === null || target.plan_id === accountOf(g)?.plan_id) return `Keep ${current}. It fits your recorded use.`;
  if (then < now) return `${target.name} is enough. Moving from ${current} would save about ${money(now - then)} a month.`;
  return `${target.name} would cover this group. It costs about ${money(then)} a month and people would stop running into limits.`;
}

function whyFor(g: G, now: number | null): string[] {
  if (g.hidden) return [];
  if (g.id === "g-product") return ["Your last 4 weeks of recorded use were worth about $95 a week at list price, or about $8 a week per person.", "In your busiest week the average person used about 30 percent of a Pro allowance.", "If use grows by a quarter, Pro still fits.", "Estimate: the provider does not publish its limits, so we used the limit you gave us."];
  if (g.id === "g-design") return ["Recorded use was about $36 a week at list price, or about $6 a week per person.", "Paying per token would cost about $156 a month for the same use, so seats still make sense.", "If use grows by a quarter, Pro still fits well."];
  if (g.id === "g-eng") return ["This group used about $1,160 a week at list price, or about $58 a week per person. That is about twice what one Pro allowance covers.", "You pay the overflow as extra use, about $2,400 a month on top of $400 in fees.", "If use grows by a quarter, Max gets tight: about 93 percent for the heaviest person."];
  if (now === null) return ["We have not checked this plan's price, so we cannot work out a saving."];
  return ["Recorded use fits the plan you have."];
}

function rowFor(g: G): AdvisorRow {
  if (g.hidden) return { group_id: g.id, group_name: g.name, status: "hidden_few", advice: null, cost_now_usd: null, cost_then_usd: null, saving_low_usd: null, saving_base_usd: null, saving_high_usd: null, confidence: null, why: [] };
  const now = cost(g, accountOf(g)?.plan_id ?? null);
  const targetId = g.recommend && g.recommend !== accountOf(g)?.plan_id ? g.recommend : accountOf(g)?.plan_id ?? null;
  const then = now === null ? null : cost(g, targetId);
  const base = now !== null && then !== null ? now - then : null;
  const ratio = (r: number, base: number) => Math.round(base >= 0 ? base * r : base / r);
  return {
    group_id: g.id, group_name: g.name, status: "shown", advice: adviceFor(g, now, then), cost_now_usd: now, cost_then_usd: then,
    saving_low_usd: base === null ? null : base === 0 ? 0 : ratio(g.ratio[0], base),
    saving_base_usd: base, saving_high_usd: base === null ? null : base === 0 ? 0 : ratio(g.ratio[1], base),
    confidence: now === null ? "low" : g.confidence, why: whyFor(g, now),
    ...depthFor(g, now, then, base),
  };
}

/** The deeper advice: change / keep, the next best plan and the "why this advice" numbers. Sales has no price, so it gets none. */
function depthFor(g: G, now: number | null, then: number | null, base: number | null): Partial<AdvisorRow> {
  if (now === null || then === null || base === null) return {};
  const keep = base === 0;
  const target = planById(g.recommend)?.name ?? "this plan";
  const current = planById(accountOf(g)?.plan_id)?.name ?? "this plan";
  const next = PLANS.find((p) => p.plan_id !== g.recommend && p.plan_id !== accountOf(g)?.plan_id && p.fee_usd_month !== null);
  const nextCost = next ? cost(g, next.plan_id) : null;
  return {
    trend: { state: "steady", which: null, recent_daily_usd: 12, usual_daily_usd: 12, ratio: 1, recheck_in_days: null, note: null },
    verdict: keep ? "keep" : "change",
    verdict_text: keep ? `${current} is already the right plan for this group.` : `Move to ${target}.`,
    next_best: next && nextCost !== null
      ? { plan: next.name, cost_month_usd: nextCost, difference_month_usd: nextCost - then, fit_status: "tight", text: `Next best: ${next.name}. It would be tight for this group, at about ${money(nextCost)} a month. Estimate.` }
      : null,
    breakdown: {
      people: seatsOf(g), seats: seatsOf(g), weekly_use_per_person_usd: 8, allowance_per_seat_week_usd: 30, typical_share_of_allowance: 0.26,
      busiest_share_of_allowance: 0.3, weeks_hit_limit: 0, weeks_observed: 4, saving_low_usd: null, saving_base_usd: base, saving_high_usd: null,
      confidence: g.confidence, confidence_notes: [], label: "Estimate",
      lines: [
        `${seatsOf(g)} people used AI here, on ${seatsOf(g)} paid ${current} seats.`,
        "A typical person used about $8 a week at list price, about 25 percent of one seat's allowance (the busiest week about 30 percent).",
        "The group did not reach its allowance in any of the last 4 weeks.",
        keep ? "Staying costs the same as today, so there is nothing to save by moving." : `Moving would save about ${money(Math.abs(base))} a month. Estimate.`,
        `Confidence: ${g.confidence}.`,
      ],
    },
  };
}

export function buildAdvisor(period = "30d"): AdvisorOut {
  const rows = GROUPS.map(rowFor);
  const counted = rows.filter((r) => r.status === "shown" && r.confidence !== "low");
  const sum = (pick: (r: AdvisorRow) => number | null) => counted.reduce((a, r) => a + (pick(r) ?? 0), 0);
  const low = sum((r) => r.saving_low_usd);
  const high = sum((r) => r.saving_high_usd);
  const unseen = counted.filter((r) => (r.saving_base_usd ?? 0) > 0 && (r.cost_then_usd ?? 0) < (r.cost_now_usd ?? 0) && r.group_id !== "g-eng").reduce((a, r) => a + (r.saving_base_usd ?? 0), 0);
  const shown = rows.filter((r) => r.status === "shown" && r.verdict);
  const summary = {
    saving_low_usd: low, saving_base_usd: sum((r) => r.saving_base_usd), saving_high_usd: high,
    groups_change: shown.filter((r) => r.verdict === "change").length, groups_keep: shown.filter((r) => r.verdict === "keep").length, groups_wait: 0,
    groups_hidden: rows.filter((r) => r.status !== "shown").length, groups_unknown: rows.filter((r) => r.status === "shown" && !r.verdict).length,
    sentence: "Estimate.", label: "Estimate",
  };
  return { period, rows, summary, saving_low_usd: low, saving_high_usd: high, depends_on_unseen_use_usd: unseen, label: "Estimate" };
}

function whatIf(body: WhatIfIn): WhatIfOut {
  let now = 0, then = 0, low = 0, high = 0;
  let known = true;
  const notes: string[] = [];
  for (const c of body.choices) {
    const g = GROUPS.find((x) => x.id === c.group_id);
    if (!g) continue;
    const a = cost(g, accountOf(g)?.plan_id ?? null);
    const b = cost(g, c.plan_id, c.seats ?? seatsOf(g));
    if (a === null || b === null) { known = false; continue; }
    now += a; then += b;
    const base = a - b;
    low += base >= 0 ? base * g.ratio[0] : base / g.ratio[0];
    high += base >= 0 ? base * g.ratio[1] : base / g.ratio[1];
    if (b < a && !notes.length) notes.push("A cheaper plan may run out sooner than we can see.");
  }
  if (!known) return { cost_now_usd: null, cost_then_usd: null, saving_low_usd: null, saving_high_usd: null, confidence: null, notes: ["We need the price of one plan before we can work this out."], label: "Estimate" };
  return { cost_now_usd: now, cost_then_usd: then, saving_low_usd: Math.round(low), saving_high_usd: Math.round(high), confidence: "medium", notes, label: "Estimate" };
}

const gate = async (orgId: string) => {
  await delay(orgId === "slow" ? 4000 : 80);
  if (orgId === "error") return HttpResponse.json({ detail: "The server had a problem." }, { status: 500 });
  if (orgId === "forbidden") return HttpResponse.json({ detail: "Your role does not include this page." }, { status: 403 });
  return null;
};

export const advisorHandlers = [
  http.get("*/v1/organisations/:org/advisor", async ({ params, request }) => {
    const orgId = String(params.org);
    const blocked = await gate(orgId);
    if (blocked) return blocked;
    const period = new URL(request.url).searchParams.get("period") ?? "30d";
    if (orgId === "empty") return HttpResponse.json({ period, rows: [], saving_low_usd: null, saving_high_usd: null, depends_on_unseen_use_usd: null, label: "Estimate" } satisfies AdvisorOut);
    return HttpResponse.json(buildAdvisor(period));
  }),
  http.post("*/v1/organisations/:org/advisor/whatif", async ({ params, request }) => {
    const blocked = await gate(String(params.org));
    if (blocked) return blocked;
    return HttpResponse.json(whatIf((await request.json()) as WhatIfIn));
  }),
  http.get("*/v1/organisations/:org/advisor/scenarios", async () => HttpResponse.json(scenarios)),
  http.post("*/v1/organisations/:org/advisor/scenarios", async ({ request }) => {
    const body = (await request.json()) as ScenarioIn;
    const made: ScenarioOut = { scenario_id: `s-${++counter}`, name: body.name, choices: body.choices, created_at: new Date().toISOString(), applied: false };
    scenarios = [made, ...scenarios];
    return HttpResponse.json(made, { status: 201 });
  }),
  http.delete("*/v1/organisations/:org/advisor/scenarios/:id", async ({ params }) => {
    scenarios = scenarios.filter((s) => s.scenario_id !== params.id);
    return new HttpResponse(null, { status: 204 });
  }),
  http.post("*/v1/organisations/:org/advisor/scenarios/:id/apply", async ({ params }) => {
    const s = scenarios.find((x) => x.scenario_id === params.id);
    if (!s) return HttpResponse.json({ detail: "We could not find that scenario." }, { status: 404 });
    let n = 0;
    for (const c of s.choices) {
      const g = GROUPS.find((x) => x.id === c.group_id);
      const a = g && accountOf(g);
      if (a) { a.plan_id = c.plan_id; a.provider = planById(c.plan_id)?.provider ?? a.provider; if (c.seats != null) a.seats = c.seats; n += 1; }
    }
    s.applied = true;
    return HttpResponse.json({ applied_to: n, message: "Your records were updated. Your real plan at the provider was not changed." });
  }),
  http.get("*/v1/organisations/:org/accounts", async () => HttpResponse.json(accounts)),
  http.post("*/v1/organisations/:org/accounts", async ({ request }) => {
    const b = (await request.json()) as AccountIn;
    const made: AccountOut = {
      account_id: `a-new-${++counter}`, name: b.name, provider: b.provider, kind: b.kind, plan_id: b.plan_id ?? null, seats: b.seats ?? null,
      fee_usd_month_override: b.fee_usd_month_override ?? null, billing_cadence: b.billing_cadence ?? "monthly", renewal_date: b.renewal_date ?? null,
      home_group_id: b.home_group_id ?? null, archived: false, seat_groups: [],
    };
    accounts = [...accounts, made];
    return HttpResponse.json(made, { status: 201 });
  }),
  http.patch("*/v1/organisations/:org/accounts/:id", async ({ params, request }) => {
    const a = accounts.find((x) => x.account_id === params.id);
    if (!a) return HttpResponse.json({ detail: "We could not find that account." }, { status: 404 });
    Object.assign(a, (await request.json()) as AccountPatch);
    if (a.seats != null) a.seat_groups = a.seat_groups.map((s) => ({ ...s, seats: a.seats as number }));
    return HttpResponse.json(a);
  }),
  http.put("*/v1/organisations/:org/tree/nodes/:group/plan", async ({ params, request }) => {
    const b = (await request.json()) as GroupPlanPut;
    const a = accounts.find((x) => x.account_id === b.account_id);
    if (!a) return HttpResponse.json({ detail: "We could not find that account." }, { status: 404 });
    a.seat_groups = [{ seat_group_id: `sg-${++counter}`, group_id: String(params.group), seats: b.seats, effective_from: "2026-12-02", effective_to: null }];
    a.seats = b.seats;
    return HttpResponse.json(a);
  }),
  http.put("*/v1/organisations/:org/teams/:team/limits", async () => HttpResponse.json({ ok: true })),
  http.get("*/v1/plans/catalog", async () => HttpResponse.json({ plans: PLANS, note: "Prices are as of the date shown. Check the provider's page before you buy." } satisfies PlanCatalogOut)),
];

/** Everything lane 3C answers (the advisor, accounts, catalog and the model mix), so index.ts needs one line. */
import { modelHandlers } from "./models";
export const advisorLaneHandlers = [...advisorHandlers, ...modelHandlers];
