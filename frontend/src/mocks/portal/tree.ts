/** The company layout for the sample company, "Northwind Labs" (80 people, 6 departments, fictional), shaped like auth/portal_schemas.py.
 *  Four layers deep; small groups are hidden with a plain reason; one hidden group sits inside a shown parent; one project has four roles.
 *  Magic company ids make other states easy to see by hand: "empty", "error", "forbidden", "slow", "manager" (sees Engineering only), "viewer" (cannot edit). */
import { delay, http, HttpResponse } from "msw";
import type { Period } from "../../features/portal/api/types";
import type { Band, ChildSummary, GroupAnalytics, LayoutGroup, LayoutResponse, ModelShare, Published, PublishStatus, SeriesPoint } from "../../features/portal/tree/types";

export type MockGroup = { id: string; parent: string | null; name: string; kind: string; weight: number; status: PublishStatus; plan?: string; limit: string; fit: string };

const shown = (id: string, parent: string | null, name: string, kind: string, weight: number, limit = "Lasts", fit = "Seems to fit", plan?: string): MockGroup => ({ id, parent, name, kind, weight, status: "shown", limit, fit, plan });
const few = (id: string, parent: string | null, name: string, kind: string, weight: number, status: PublishStatus = "hidden_few"): MockGroup => ({ id, parent, name, kind, weight, status, limit: "Not stated", fit: "Not enough data yet" });

export const NORTHWIND: MockGroup[] = [
  shown("g-eng", null, "Engineering", "Department", 205, "At risk", "Consider a bigger plan", "Claude Max, 24 seats"),
  shown("g-platform", "g-eng", "Platform", "Team", 96, "Lasts", "Seems to fit", "Claude Max, 8 seats"),
  shown("g-core", "g-platform", "Core API", "Team", 52, "Lasts", "Seems to fit"),
  shown("g-search", "g-core", "Search", "Team", 22, "Lasts", "A cheaper plan may fit"),
  few("g-billing", "g-platform", "Billing", "Team", 18),
  shown("g-infra", "g-eng", "Infra", "Team", 60, "Lasts", "A cheaper plan may fit"),
  few("g-mobile", "g-eng", "Mobile", "Team", 14),
  shown("g-web", "g-eng", "Website relaunch", "Project", 24, "Lasts", "Seems to fit"),
  few("g-web-design", "g-web", "Designer", "Role", 6),
  few("g-web-dev", "g-web", "Developer", "Role", 9),
  few("g-web-writer", "g-web", "Writer", "Role", 4),
  few("g-web-pm", "g-web", "PM", "Role", 5),
  shown("g-support", null, "Support", "Department", 120, "Lasts", "Seems to fit", "Pay per use"),
  shown("g-email", "g-support", "Email support", "Team", 70),
  shown("g-chat", "g-support", "Chat support", "Team", 45),
  shown("g-data", null, "Data", "Department", 62, "Lasts", "Seems to fit"),
  shown("g-analytics", "g-data", "Analytics", "Team", 40),
  few("g-ml", "g-data", "ML", "Team", 15, "hidden_hold"),
  shown("g-sales", null, "Sales", "Department", 48, "Not stated", "Not enough data yet"),
  shown("g-inbound", "g-sales", "Inbound", "Team", 20),
  shown("g-outbound", "g-sales", "Outbound", "Team", 14),
  few("g-partners", "g-sales", "Partners", "Team", 6),
  few("g-events", "g-sales", "Events", "Team", 5),
  few("g-design", null, "Design", "Department", 30),
  shown("g-ops", null, "Operations", "Department", 38),
];

const DAYS: Record<Period, number> = { "7d": 7, "30d": 30, "90d": 90, this_month: 17, last_month: 30 };
const iso = (d: Date) => d.toISOString().slice(0, 10);
const wobble = (i: number, k: number) => {
  const x = Math.sin(i * 12.9898 + k * 78.233) * 43758.5453;
  return x - Math.floor(x);
};
export const hashOf = (s: string) => [...s].reduce((a, c) => (a * 31 + c.charCodeAt(0)) % 9973, 7);
const r2 = (n: number) => Math.round(n * 100) / 100;

/** Daily points for up to a month, weekly points beyond. `weight` is dollars per working day. */
export function buildPoints(weight: number, period: Period, seed: string, now = new Date()): SeriesPoint[] {
  const days = DAYS[period];
  const k = hashOf(seed);
  const daily: SeriesPoint[] = [];
  for (let i = days - 1; i >= 0; i--) {
    const d = new Date(now.getTime() - (i + 1) * 86_400_000);
    const weekend = d.getUTCDay() === 0 || d.getUTCDay() === 6;
    const cost = r2(weight * (weekend ? 0.3 : 1) * (1 + (days - i) * 0.004) * (0.85 + wobble(i, k) * 0.3));
    daily.push({ start: iso(d), cost_usd: cost, calls: Math.round(cost * 340), tokens: Math.round(cost * 340 * 2400) });
  }
  if (days <= 31) return daily;
  const weeks: SeriesPoint[] = [];
  for (let i = 0; i < daily.length; i += 7) {
    const chunk = daily.slice(i, i + 7);
    weeks.push({ start: chunk[0].start, cost_usd: r2(chunk.reduce((s, p) => s + p.cost_usd, 0)), calls: chunk.reduce((s, p) => s + p.calls, 0), tokens: chunk.reduce((s, p) => s + p.tokens, 0) });
  }
  return weeks;
}

const totalOf = (series: SeriesPoint[]) => ({ cost_usd: r2(series.reduce((s, p) => s + p.cost_usd, 0)), calls: series.reduce((s, p) => s + p.calls, 0), tokens: series.reduce((s, p) => s + p.tokens, 0) });
const bandOf = (weight: number): Band => (weight >= 100 ? "25_or_more" : "min_or_more");

export function hiddenOf(status: PublishStatus): Published {
  const reason = status === "hidden_hold" ? "Someone joined or moved here in the last 7 days, so numbers are held back for now." : status === "hidden_few" ? "Fewer than 5 people used AI here in this period." : "Numbers for this group are not shown.";
  return { status, reason, band: status === "hidden_few" ? "fewer_than_min" : null, includes_small_groups: false, figures: null, series: [] };
}

export function publishedOf(g: MockGroup, period: Period, all: MockGroup[]): Published {
  if (g.status !== "shown") return hiddenOf(g.status);
  const series = buildPoints(g.weight, period, g.id);
  const smallInside = all.some((x) => x.parent === g.id && x.status !== "shown");
  return { status: "shown", reason: null, band: bandOf(g.weight), includes_small_groups: smallInside, figures: totalOf(series), series };
}

const MODELS = ["Claude Opus", "Claude Sonnet", "Claude Haiku", "GPT-4o mini", "Gemini Flash", "Open model"];
export function modelsOf(g: MockGroup): ModelShare[] {
  const n = g.weight > 100 ? 6 : g.weight > 40 ? 4 : 3;
  const raw = MODELS.slice(0, n).map((_, i) => (n - i) * (0.8 + wobble(i, hashOf(g.id)) * 0.4));
  const sum = raw.reduce((a, b) => a + b, 0);
  return raw.map((v, i) => ({ model: MODELS[i], share_of_calls: r2(v / sum), share_of_cost: r2(i === 0 ? Math.min(0.9, (v / sum) * 1.4) : (v / sum) * 0.7) }));
}

export function analyticsOf(g: MockGroup, period: Period, all: MockGroup[]): GroupAnalytics {
  const published = publishedOf(g, period, all);
  const kids = all.filter((x) => x.parent === g.id);
  if (g.status !== "shown") {
    return { group_id: g.id, name: g.name, period, published, models: [], children: [], other_small_groups: null, limit_status: null, plan_fit: null, explain: "Counts, models and cost only." };
  }
  const children: ChildSummary[] = kids.filter((k) => k.status === "shown" || kids.filter((x) => x.status !== "shown").length < 2 || k.kind === "Role").map((k) => ({ group_id: k.id, name: k.name, published: publishedOf(k, period, all) }));
  // Two or more small groups side by side are added together (when the sum is big enough) instead of listed one by one.
  const smalls = kids.filter((k) => k.status !== "shown");
  const merged = smalls.length >= 2 && smalls.every((k) => k.kind !== "Role");
  const listed = merged ? children.filter((c) => (all.find((x) => x.id === c.group_id) as MockGroup).status === "shown") : children;
  let other: Published | null = null;
  if (merged) {
    const series = buildPoints(smalls.reduce((s, k) => s + k.weight, 0), period, `${g.id}-other`);
    other = { status: "shown", reason: null, band: "min_or_more", includes_small_groups: true, figures: totalOf(series), series };
  }
  return { group_id: g.id, name: g.name, period, published, models: modelsOf(g), children: listed, other_small_groups: other, limit_status: g.limit, plan_fit: g.fit, explain: "Spend is at list price, not an invoice." };
}

export function toLayout(g: MockGroup, depth: number, pos: number): LayoutGroup {
  return { group_id: g.id, parent_id: g.parent, name: g.name, kind: g.kind, depth, position: pos, plan_name: g.plan ?? null, status: g.status };
}

const stores = new Map<string, MockGroup[]>();
export const storeFor = (org: string): MockGroup[] => {
  if (!stores.has(org)) stores.set(org, org === "empty" ? [] : NORTHWIND.map((g) => ({ ...g })));
  return stores.get(org) as MockGroup[];
};
/** Tests call this between cases so an edit in one does not leak into the next. */
export const resetTreeMock = () => stores.clear();

const depthOf = (all: MockGroup[], g: MockGroup): number => (g.parent ? 1 + depthOf(all, all.find((x) => x.id === g.parent) as MockGroup) : 1);
const subtree = (all: MockGroup[], id: string): Set<string> => {
  const out = new Set<string>([id]);
  for (let grew = true; grew; ) {
    grew = false;
    for (const g of all) if (g.parent && out.has(g.parent) && !out.has(g.id)) (out.add(g.id), (grew = true));
  }
  return out;
};

export function layoutFor(org: string): LayoutResponse {
  const all = storeFor(org);
  const manager = org === "manager";
  const keep = manager ? subtree(all, "g-eng") : null;
  const groups = all
    .filter((g) => !keep || keep.has(g.id))
    .map((g, i) => toLayout({ ...g, parent: manager && g.id === "g-eng" ? null : g.parent }, depthOf(all, g), i));
  return { groups, caps: { max_depth: 6, max_inside_one_group: 200, max_groups: 2000 }, your_group_id: manager ? "g-eng" : null, can_edit: !manager && org !== "viewer", note: "History follows the company layout as it is now." };
}

const gate = async (org: string) => {
  await delay(org === "slow" ? 4000 : 80);
  if (org === "error") return HttpResponse.json({ detail: "The server had a problem." }, { status: 500 });
  if (org === "forbidden") return HttpResponse.json({ detail: "Your role does not include this page." }, { status: 403 });
  return null;
};

export const treeHandlers = [
  http.get("*/v1/organisations/:org/tree", async ({ params }) => {
    const org = String(params.org);
    return (await gate(org)) ?? HttpResponse.json(layoutFor(org));
  }),
  http.get("*/v1/organisations/:org/tree/nodes/:group/analytics", async ({ params, request }) => {
    const org = String(params.org);
    const blocked = await gate(org);
    if (blocked) return blocked;
    const all = storeFor(org);
    const g = all.find((x) => x.id === params.group);
    if (!g || (org === "manager" && !subtree(all, "g-eng").has(g.id))) return HttpResponse.json({ detail: "No such group." }, { status: 404 });
    const raw = new URL(request.url).searchParams.get("period") ?? "30d";
    return HttpResponse.json(analyticsOf(g, (raw in DAYS ? raw : "30d") as Period, all));
  }),
  http.post("*/v1/organisations/:org/tree/nodes", async ({ params, request }) => {
    const all = storeFor(String(params.org));
    const body = (await request.json()) as { name: string; kind?: string | null; parent_id?: string | null };
    if (all.some((g) => g.parent === (body.parent_id ?? null) && g.name.toLowerCase() === body.name.toLowerCase())) return HttpResponse.json({ detail: "A group with that name is already there." }, { status: 409 });
    const made: MockGroup = { id: `g-new-${all.length + 1}`, parent: body.parent_id ?? null, name: body.name, kind: body.kind ?? "", weight: 10, status: "hidden_few", limit: "Not stated", fit: "Not enough data yet" };
    all.push(made);
    return HttpResponse.json(toLayout(made, depthOf(all, made), all.length), { status: 201 });
  }),
  http.patch("*/v1/organisations/:org/tree/nodes/:group", async ({ params, request }) => {
    const all = storeFor(String(params.org));
    const g = all.find((x) => x.id === params.group);
    if (!g) return HttpResponse.json({ detail: "No such group." }, { status: 404 });
    const body = (await request.json()) as { name?: string; kind?: string | null; parent_id?: string | null };
    if (body.name) g.name = body.name;
    if ("kind" in body) g.kind = body.kind ?? "";
    if ("parent_id" in body) g.parent = body.parent_id ?? null;
    return HttpResponse.json(toLayout(g, depthOf(all, g), 0));
  }),
  http.delete("*/v1/organisations/:org/tree/nodes/:group", ({ params }) => {
    const org = String(params.org);
    const all = storeFor(org);
    if (all.some((x) => x.parent === params.group)) return HttpResponse.json({ detail: "This group still has groups inside it. Move or delete them first." }, { status: 409 });
    stores.set(org, all.filter((x) => x.id !== params.group));
    return new HttpResponse(null, { status: 204 });
  }),
];
