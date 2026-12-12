/** The company portal's REAL answers (shapes frozen in the backend's portal_schemas.py) and the small functions that turn
 *  them into what the screens draw. Every function reads defensively: a missing or odd field gives a plain empty
 *  value, never a crash. The browser-only sample site answers with these same shapes (see mocks/portal/real_samples). */
import type { BiggestGroup, HomeResponse, NextStep, Period, SpendSeries } from "./types";

export type RealPublished = {
  status?: string; reason?: string | null; band?: string | null; includes_small_groups?: boolean;
  figures?: { calls?: number; tokens?: number; cost_usd?: number } | null;
  series?: Array<{ start: string; calls?: number; tokens?: number; cost_usd?: number }>;
};
export type RealTrend = { points?: Array<{ day: string; spend_usd?: number; calls?: number }>; spike?: boolean; note?: string | null };
export type RealChild = { group_id?: string; name?: string; published?: RealPublished; trend?: RealTrend | null };
/** The plain-words line for a group whose last days jumped above its own usual, or null. */
export const spikeNote = (t?: RealTrend | null): string | null => (t && t.spike ? (typeof t.note === "string" && t.note) || "Use is well above this group's usual." : null);
export type RealHome = {
  period?: string;
  tiles?: Array<{ key: string; label?: string; value: number | null; explain?: string; low?: number | null; high?: number | null; tag?: string | null; note?: string | null; text?: string | null; depends_on_unseen?: number | null }>;
  by_group?: RealChild[];
  next_steps?: string[];
  alert_count?: number;
  groups_note?: string | null;
};

export const HIDDEN_REASON = "Hidden to protect privacy: too few people to show this safely.";
export const isShown = (p?: RealPublished | null) => !!p && p.status === "shown" && !!p.figures;
export const reasonOf = (p?: RealPublished | null) => (p?.reason && p.reason.trim()) || HIDDEN_REASON;
const num = (v: unknown, d = 0) => (typeof v === "number" && Number.isFinite(v) ? v : d);
export const isOtherSmall = (name?: string) => /^other small groups$/i.test(name ?? "");

const tile = (h: RealHome, key: string) => (Array.isArray(h.tiles) ? h.tiles : []).find((t) => t?.key === key);

/** A short sentence from the real "next steps" text turned into one button, when we know where it belongs. */
function stepTarget(text: string): { action_label: string; to: string } | null {
  const t = text.toLowerCase();
  if (t.includes("invited") || t.includes("invite")) return { action_label: "Open People", to: "/people?tab=invites" };
  if (t.includes("plan")) return { action_label: "Open the plan advisor", to: "/advisor" };
  if (t.includes("cap") || t.includes("limit")) return { action_label: "Open settings", to: "/settings" };
  return null;
}
function stepKind(text: string): NextStep["kind"] {
  const t = text.toLowerCase();
  return t.includes("invite") ? "invites_not_joined" : t.includes("too small") ? "plan_too_small" : t.includes("too big") ? "plan_too_big" : t.includes("cap") ? "no_cap" : t.includes("hidden") ? "group_not_connected" : "notice_not_read";
}

export function seriesFromGroups(groups: RealChild[]): SpendSeries {
  const withSeries = groups.filter((g) => isShown(g.published) && Array.isArray(g.published?.series) && (g.published?.series?.length ?? 0) > 0);
  const dates = [...new Set(withSeries.flatMap((g) => (g.published?.series ?? []).map((p) => p.start)))].sort();
  const keys = withSeries.map((g, i) => ({ key: g.group_id ?? `g${i}`, name: g.name ?? "Group", g }));
  const gap = dates.length > 1 ? (Date.parse(dates[1]) - Date.parse(dates[0])) / 86_400_000 : 1;
  const points = dates.map((date) => {
    const values: Record<string, number> = {};
    for (const k of keys) values[k.key] = num((k.g.published?.series ?? []).find((p) => p.start === date)?.cost_usd);
    return { date, values };
  });
  return { granularity: gap >= 6 ? "week" : "day", groups: keys.map(({ key, name }) => ({ key, name })), points };
}

export function homeFromReal(raw: RealHome | null | undefined, period: Period): HomeResponse {
  const h = raw ?? {};
  const all = (Array.isArray(h.by_group) ? h.by_group : []).filter((g): g is RealChild => !!g && typeof g === "object");
  const spent = tile(h, "spent")?.value ?? null;
  const change = tile(h, "change")?.value ?? null;
  const saveTile = tile(h, "save");
  const save = saveTile?.value ?? null;
  const calls = tile(h, "calls")?.value ?? null;
  const other = all.find((g) => isOtherSmall(g.name));
  const listed = all.filter((g) => !isOtherSmall(g.name));
  const total = num(spent) || listed.reduce((s, g) => s + num(g.published?.figures?.cost_usd), 0) + num(other?.published?.figures?.cost_usd);
  const biggest: BiggestGroup[] = listed.map((g) =>
    isShown(g.published)
      ? { id: g.group_id ?? "", name: g.name ?? "Group", status: "shown" as const, spend_usd: num(g.published?.figures?.cost_usd), share: total > 0 ? num(g.published?.figures?.cost_usd) / total : 0, includes_smaller_groups: !!g.published?.includes_small_groups, spike_note: spikeNote(g.trend), trend: g.trend?.points?.length ? { points: g.trend.points.map((p) => ({ day: p.day, spend_usd: num(p.spend_usd), calls: num(p.calls) })), spike: !!g.trend.spike, note: g.trend.note ?? null } : null }
      : { id: g.group_id ?? "", name: g.name ?? "Group", status: "hidden" as const, reason: reasonOf(g.published) },
  );
  const steps: NextStep[] = (Array.isArray(h.next_steps) ? h.next_steps : []).map((raw, i) => {
    const text = typeof raw === "string" ? raw : "";
    const target = stepTarget(text);
    return { id: `n${i}`, kind: stepKind(text), text, action_label: target?.action_label ?? "", to: target?.to ?? "" };
  });
  const hasData = num(calls) > 0 || num(spent) > 0 || biggest.some((b) => b.status === "shown");
  return {
    company_name: "",
    period: (h.period as Period) ?? period,
    state: hasData ? "ok" : "empty",
    data_through: null,
    tiles: {
      spend: { usd: spent, includes_personal_usd: null, ...(tile(h, "spent")?.text ? { text: tile(h, "spent")?.text as string } : {}) },
      vs_previous: change === null ? { state: "no_earlier" } : { state: "ok", pct: change / 100 },
      saving: save === null ? { state: "none", ...(saveTile?.text ? { text: saveTile.text } : {}) } : { state: "found", low_usd: num(saveTile?.low, save), high_usd: num(saveTile?.high, save), depends_on_unseen_usd: num(saveTile?.depends_on_unseen), per: "month", tag: saveTile?.tag ?? "Estimate" },
      calls: { count: calls, priced_share: null, ...(tile(h, "calls")?.text ? { text: tile(h, "calls")?.text as string } : {}) },
    },
    series: seriesFromGroups(listed),
    biggest_groups: biggest,
    smaller_groups_usd: isShown(other?.published) ? num(other?.published?.figures?.cost_usd) : null,
    next_steps: steps,
    alerts: { open_count: num(h.alert_count), items: [] },
    groups_note: h.groups_note ?? null,
    models_in_use: null,
    not_started_groups: [],
  };
}
