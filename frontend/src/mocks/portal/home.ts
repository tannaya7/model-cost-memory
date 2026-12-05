/** The Home answer for the sample company, "Northwind Labs" (80 people, fictional), in the REAL shape of the server's answer
 *  (mocks/portal/real_samples/home.admin.json is a capture of it; values here are adapted, the shape is identical).
 *  Magic company ids make the other states easy to see by hand: "empty", "error", "forbidden", "slow". */
import { delay, http, HttpResponse } from "msw";
import type { Period, SpendSeries } from "../../features/portal/api/types";
import type { RealHome } from "../../features/portal/api/real";
import sample from "./real_samples/home.admin.json";

const GROUPS = [
  { key: "eng", name: "Engineering", base: 205, weekend: 0.35 },
  { key: "support", name: "Support", base: 120, weekend: 0.2 },
  { key: "data", name: "Data", base: 62, weekend: 0.3 },
  { key: "sales", name: "Sales", base: 48, weekend: 0.1 },
  { key: "other", name: "Other", base: 38, weekend: 0.25 },
];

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

/** The real answer's shape with a few values adapted so every part of the screen has something to show. */
export function buildRealHome(orgId: string, period: Period): RealHome {
  const home = JSON.parse(JSON.stringify(sample)) as RealHome & { by_group: NonNullable<RealHome["by_group"]> };
  home.period = period;
  if (empty(orgId)) {
    home.tiles = (home.tiles ?? []).map((t) => ({ ...t, value: t.key === "change" || t.key === "save" ? null : 0 }));
    home.by_group = [];
    home.next_steps = [];
    home.alert_count = 0;
    return home;
  }
  for (const t of home.tiles ?? []) if (t.key === "save") { t.value = 1200; t.low = 900; t.high = 1500; t.tag = "Estimate"; t.text = null; t.depends_on_unseen = 300; t.note = "Of which about $300 a month depends on use we cannot see."; }
  home.next_steps = [
    "Some people were invited but have not joined yet. Open People to send their links again.",
    "A group may need a bigger plan: it hit its limit on three days this week.",
    "No monthly cap is set. A cap lets us warn you before you pass it.",
  ];
  home.alert_count = 3;
  return home;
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
    return HttpResponse.json(buildRealHome(orgId, period));
  }),
];
