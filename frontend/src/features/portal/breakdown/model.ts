/** Turns a breakdown answer into chart series and table rows. Only rows that are shown ever carry figures. */
import { count, usd } from "../../../ui/format";
import { BREAKDOWN } from "../copy";
import { isShown, type Figures, type Published, type SeriesPoint } from "../tree/types";
import type { BreakdownResponse, Measure } from "./api";
import type { ChartSeries } from "./StackedChart";

export const valueOf = (m: Measure, x: Figures | SeriesPoint): number => (m === "cost" ? x.cost_usd : m === "calls" ? x.calls : x.tokens);
export const formatter = (m: Measure) => (m === "cost" ? (n: number) => usd(n, { compact: true }) : (n: number) => count(Math.round(n)));
export const measureWord = (m: Measure) => (m === "cost" ? BREAKDOWN.measureSpend : m === "calls" ? BREAKDOWN.measureCalls : BREAKDOWN.measureTokens);

export type Line = { key: string; label: string; published: Published; kind: "row" | "other" | "notLinked" };

/** Every line of the table, in the order the server gave, then the merged small groups, then "not linked to an account". */
export function linesOf(d: BreakdownResponse): Line[] {
  const out: Line[] = d.rows.map((r) => ({ key: r.key, label: r.label, published: r.published, kind: "row" }));
  if (d.other_small_groups && isShown(d.other_small_groups)) out.push({ key: "__other", label: BREAKDOWN.smallerGroups, published: d.other_small_groups, kind: "other" });
  if (d.not_linked_to_an_account && isShown(d.not_linked_to_an_account)) out.push({ key: "__notlinked", label: BREAKDOWN.notLinked, published: d.not_linked_to_an_account, kind: "notLinked" });
  return out;
}

/** The total of the rows that are shown. A hidden row adds nothing here, and nothing is worked out by subtraction. */
export const shownTotal = (lines: Line[], m: Measure) => lines.reduce((s, l) => s + (isShown(l.published) ? valueOf(m, l.published.figures) : 0), 0);

/** The five biggest shown lines get a colour each; the rest are added into one muted "Other groups" series. */
export function chartOf(lines: Line[], m: Measure): { buckets: string[]; series: ChartSeries[] } {
  const shown = lines.filter((l) => isShown(l.published)).sort((a, b) => valueOf(m, b.published.figures!) - valueOf(m, a.published.figures!));
  const buckets = [...new Set(shown.flatMap((l) => l.published.series.map((p) => p.start)))].sort();
  const toSeries = (l: Line): ChartSeries => ({ key: l.key, name: l.label, values: Object.fromEntries(l.published.series.map((p) => [p.start, valueOf(m, p)])) });
  const top = shown.slice(0, 5).map(toSeries);
  const rest = shown.slice(5);
  if (rest.length) {
    const values: Record<string, number> = {};
    for (const l of rest) for (const p of l.published.series) values[p.start] = (values[p.start] ?? 0) + valueOf(m, p);
    top.push({ key: "__rest", name: BREAKDOWN.otherGroups, values, muted: true });
  }
  return { buckets, series: top };
}
