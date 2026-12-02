/** The Home answer for the sample company, "Northwind Labs" (80 people, 6 departments, fictional).
 *  Numbers are built from a daily series so the tiles, chart and group list agree with each other.
 *  Magic company ids make the other states easy to see by hand: "empty", "error", "forbidden", "slow". */
import { delay, http, HttpResponse } from "msw";
import type { BiggestGroup, HomeResponse, Period, SpendSeries } from "../../features/portal/api/types";

const GROUPS = [
  { key: "eng", name: "Engineering", base: 205, weekend: 0.35 },
  { key: "support", name: "Support", base: 120, weekend: 0.2 },
  { key: "data", name: "Data", base: 62, weekend: 0.3 },
  { key: "sales", name: "Sales", base: 48, weekend: 0.1 },
  { key: "other", name: "Other", base: 38, weekend: 0.25 },
];
const DESIGN_SHARE = 0.055; // Design (6 people) is hidden: it sits inside the company total with no line of its own.

const DAYS: Record<Period, number> = { "7d": 7, "30d": 30, "90d": 90, this_month: 17, last_month: 30 };
const iso = (d: Date) => d.toISOString().slice(0, 10);
/** A steady pseudo-random number between 0 and 1, so the sample looks the same on every load. */
const wobble = (i: number, k: number) => {
  const x = Math.sin(i * 12.9898 + k * 78.233) * 43758.5453;
  return x - Math.floor(x);
};

export function buildSeries(period: Period, now = new Date()): SpendSeries {
  const days = DAYS[period];
  const daily: SpendSeries["points"] = [];
  for (let i = days - 1; i >= 0; i--) {
    const d = new Date(now.getTime() - (i + 1) * 86_400_000);
    const dow = d.getUTCDay();
    const weekend = dow === 0 || dow === 6;
    const growth = 1 + (days - i) * 0.004;
    const values: Record<string, number> = {};
    GROUPS.forEach((g, k) => {
      const spike = g.key === "eng" && i === 9 ? 2.4 : 1; // a runaway loop one Tuesday
      values[g.key] = Math.round(g.base * (weekend ? g.weekend : 1) * growth * spike * (0.85 + wobble(i, k) * 0.3) * 100) / 100;
    });
    daily.push({ date: iso(d), values });
  }
  if (days <= 31) return { granularity: "day", groups: GROUPS.map(({ key, name }) => ({ key, name })), points: daily };
  const points: SpendSeries["points"] = [];
  for (let i = 0; i < daily.length; i += 7) {
    const values: Record<string, number> = {};
    for (const p of daily.slice(i, i + 7)) for (const [k, v] of Object.entries(p.values)) values[k] = Math.round(((values[k] ?? 0) + v) * 100) / 100;
    points.push({ date: daily[i].date, values });
  }
  return { granularity: "week", groups: GROUPS.map(({ key, name }) => ({ key, name })), points };
}

export function buildHome(orgId: string, period: Period): HomeResponse {
  const series = buildSeries(period);
  const totals: Record<string, number> = {};
  for (const p of series.points) for (const [k, v] of Object.entries(p.values)) totals[k] = (totals[k] ?? 0) + v;
  const listed = Object.values(totals).reduce((a, b) => a + b, 0);
  const spend = Math.round(listed / (1 - DESIGN_SHARE));
  const row = (key: string, id: string, name: string, merged = false): BiggestGroup => ({ id, name, status: "shown", spend_usd: Math.round(totals[key]), share: totals[key] / spend, includes_smaller_groups: merged });
  const biggest: BiggestGroup[] = [
    row("eng", "g-eng", "Engineering"),
    row("support", "g-support", "Support"),
    row("data", "g-data", "Data"),
    row("sales", "g-sales", "Sales"),
    { id: "g-design", name: "Design", status: "hidden", reason: "Hidden to protect privacy: fewer than 5 people." },
  ];
  if (empty(orgId)) {
    return {
      company_name: "Northwind Labs", period, state: "empty", data_through: null,
      tiles: { spend: { usd: 0, includes_personal_usd: null }, vs_previous: { state: "no_earlier" }, saving: { state: "none" }, calls: { count: 0, priced_share: 0 } },
      series: { granularity: "day", groups: [], points: [] }, biggest_groups: [], smaller_groups_usd: null, next_steps: [], alerts: { open_count: 0, items: [] }, models_in_use: 0, not_started_groups: [],
    };
  }
  return {
    company_name: "Northwind Labs", period, state: "ok", data_through: new Date(Date.now() - 4 * 60_000).toISOString(),
    tiles: {
      spend: { usd: spend, includes_personal_usd: Math.round(spend * 0.012) },
      vs_previous: { state: "ok", pct: 0.12 },
      saving: { state: "found", low_usd: 920, high_usd: 1480, depends_on_unseen_usd: 310, per: "month" },
      calls: { count: Math.round(spend * 8.6), priced_share: 0.94 },
    },
    series, biggest_groups: biggest, smaller_groups_usd: null,
    next_steps: [
      { id: "n1", kind: "plan_too_small", text: "Data's plan may be too small. It hit its limit on three days this week.", action_label: "Open the plan advisor", to: "/advisor" },
      { id: "n2", kind: "invites_not_joined", text: "Invite or remind 4 people who have not joined yet.", action_label: "Open the invites", to: "/people?tab=invites" },
      { id: "n3", kind: "no_cap", text: "No monthly cap is set. A cap lets us warn you before you pass it.", action_label: "Set a monthly cap", to: "/settings" },
    ],
    alerts: {
      open_count: 3,
      items: [
        { id: "a1", kind: "limit_near", text: "Support used 87% of its weekly limit.", to: "/alerts" },
        { id: "a2", kind: "spend_jump", text: "Engineering spent far more than usual on Tuesday.", to: "/alerts" },
        { id: "a3", kind: "model_retiring", text: "One model you use will be shut down on 15 Jan.", to: "/alerts" },
      ],
    },
    models_in_use: 5,
    not_started_groups: [],
  };
}
const empty = (orgId: string) => orgId === "empty";

export const homeHandlers = [
  http.get("*/v1/organisations/:org/home", async ({ params, request }) => {
    const orgId = String(params.org);
    await delay(orgId === "slow" ? 4000 : 150);
    if (orgId === "error") return HttpResponse.json({ detail: "The server had a problem." }, { status: 500 });
    if (orgId === "forbidden") return HttpResponse.json({ detail: "Your role does not include this page." }, { status: 403 });
    const raw = new URL(request.url).searchParams.get("period") ?? "30d";
    const period = (raw in DAYS ? raw : "30d") as Period;
    return HttpResponse.json(buildHome(orgId, period));
  }),
];
