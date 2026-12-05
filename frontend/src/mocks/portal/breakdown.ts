/** The Breakdown answer for the sample company, shaped like auth/portal_schemas.py BreakdownOut.
 *  Magic company ids: "empty" (no calls), "allhidden" (every row hidden), "error", "forbidden", "slow". */
import { delay, http, HttpResponse } from "msw";
import type { Period } from "../../features/portal/api/types";
import type { Published, PublishStatus } from "../../features/portal/tree/types";
import { NORTHWIND, buildPoints, hiddenOf, type MockGroup } from "./tree";

type Rep = { key: string; label: string; weight: number; status: PublishStatus };
const PERIODS = ["7d", "30d", "90d", "this_month", "last_month"];

const pub = (weight: number, period: Period, seed: string): Published => {
  const series = buildPoints(weight, period, seed);
  return {
    status: "shown", reason: null, band: weight >= 100 ? "25_or_more" : "min_or_more", includes_small_groups: false,
    figures: { cost_usd: Math.round(series.reduce((s, p) => s + p.cost_usd, 0) * 100) / 100, calls: series.reduce((s, p) => s + p.calls, 0), tokens: series.reduce((s, p) => s + p.tokens, 0) },
    series,
  };
};

const atLevel = (n: number): Rep[] => {
  const depth = (g: MockGroup): number => (g.parent ? 1 + depth(NORTHWIND.find((x) => x.id === g.parent) as MockGroup) : 1);
  return NORTHWIND.filter((g) => depth(g) === n && g.kind !== "Role").map((g) => ({ key: g.id, label: g.name, weight: g.weight, status: g.status }));
};
const ROLES: Rep[] = [
  { key: "r-dev", label: "Developer", weight: 130, status: "shown" },
  { key: "r-designer", label: "Designer", weight: 40, status: "shown" },
  { key: "r-agent", label: "Support agent", weight: 95, status: "shown" },
  { key: "r-pm", label: "PM", weight: 28, status: "shown" },
  { key: "r-writer", label: "Writer", weight: 5, status: "hidden_few" },
];
const ACCOUNTS: Rep[] = [
  { key: "a-max", label: "Claude Max team seats", weight: 150, status: "shown" },
  { key: "a-api", label: "OpenAI API project key", weight: 120, status: "shown" },
  { key: "a-cursor", label: "Cursor Business", weight: 60, status: "shown" },
  { key: "a-test", label: "Test key", weight: 4, status: "hidden_few" },
];

export function buildBreakdown(org: string, by: string, level: number | null, period: Period) {
  if (org === "allhidden") {
    const rows = atLevel(2).slice(0, 4).map((r) => ({ key: r.key, label: r.label, published: hiddenOf("hidden_few") }));
    return { by, period, rows, other_small_groups: null, not_linked_to_an_account: null, note: "" };
  }
  if (org === "empty") return { by, period, rows: [], other_small_groups: null, not_linked_to_an_account: null, note: "" };
  const base = by === "department" ? atLevel(level ?? 1) : by === "team" ? atLevel(level ?? 2) : by === "role" ? ROLES : ACCOUNTS;
  const rows = base.map((r) => ({ key: r.key, label: r.label, published: r.status === "shown" ? pub(r.weight, period, r.key) : hiddenOf(r.status) }));
  const smalls = base.filter((r) => r.status !== "shown");
  // Small teams side by side are added together into one row (names left out); other cuts list a hidden row by name only.
  const merged = by === "team" && smalls.length >= 2;
  return {
    by,
    period,
    rows: merged ? rows.filter((r) => r.published.status === "shown") : rows,
    other_small_groups: merged ? pub(smalls.reduce((s, r) => s + r.weight, 0), period, `${by}-other`) : null,
    not_linked_to_an_account: by === "account" ? pub(12, period, "notlinked") : null,
    note: by === "account" ? "Flat plans show their fixed price in Settings, never as made-up cost per call." : "Totals can differ from Home when people chose to count personal projects here.",
  };
}

export const breakdownHandlers = [
  http.get("*/v1/organisations/:org/breakdown", async ({ params, request }) => {
    const org = String(params.org);
    await delay(org === "slow" ? 4000 : 80);
    if (org === "error") return HttpResponse.json({ detail: "The server had a problem." }, { status: 500 });
    if (org === "forbidden") return HttpResponse.json({ detail: "Your role does not include this page." }, { status: 403 });
    const u = new URL(request.url);
    const raw = u.searchParams.get("period") ?? "30d";
    const lv = Number(u.searchParams.get("level") ?? "");
    return HttpResponse.json(buildBreakdown(org, u.searchParams.get("by") ?? "team", lv >= 1 ? lv : null, (PERIODS.includes(raw) ? raw : "30d") as Period));
  }),
  http.get("*/v1/organisations/:org/breakdown/export.csv", ({ request }) => {
    const u = new URL(request.url);
    return new HttpResponse("group,spend\nHidden,\n", { headers: { "content-type": "text/csv", "content-disposition": `attachment; filename="breakdown-${u.searchParams.get("by")}.csv"` } });
  }),
];
