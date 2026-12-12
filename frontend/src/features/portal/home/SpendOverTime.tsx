import { useEffect, useMemo, useState } from "react";
import { usd } from "../../../ui/format";
import type { SpendSeries } from "../api/types";
import { HOME } from "../copy";
import { ChartWithTable } from "../shared/ChartWithTable";
import { dayLabel } from "../shared/format";

const COLOURS = ["var(--series-1)", "var(--series-2)", "var(--series-3)", "var(--series-4)", "var(--series-5)"];
const colourOf = (i: number, key: string) => (key === "other" ? "var(--color-muted)" : COLOURS[i % COLOURS.length]);

/** On a phone the bars would be too thin to read: join days into weeks. */
export function toWeeks(series: SpendSeries): SpendSeries {
  if (series.granularity === "week") return series;
  const points: SpendSeries["points"] = [];
  for (let i = 0; i < series.points.length; i += 7) {
    const chunk = series.points.slice(i, i + 7);
    const values: Record<string, number> = {};
    for (const p of chunk) for (const [k, v] of Object.entries(p.values)) values[k] = (values[k] ?? 0) + v;
    points.push({ date: chunk[0].date, values });
  }
  return { ...series, granularity: "week", points };
}

const useNarrow = () => {
  const [narrow, setNarrow] = useState(() => typeof window !== "undefined" && window.innerWidth < 640);
  useEffect(() => {
    const on = () => setNarrow(window.innerWidth < 640);
    window.addEventListener("resize", on);
    return () => window.removeEventListener("resize", on);
  }, []);
  return narrow;
};

/** Spend per day or week, stacked by group. Names under the chart show or hide a group. */
export function SpendOverTime({ series }: { series: SpendSeries }) {
  const narrow = useNarrow();
  const shown = useMemo(() => (narrow ? toWeeks(series) : series), [narrow, series]);
  const [off, setOff] = useState<Set<string>>(new Set());
  const groups = shown.groups.filter((g) => !off.has(g.key));
  const totals = shown.points.map((p) => groups.reduce((s, g) => s + (p.values[g.key] ?? 0), 0));
  const max = Math.max(1, ...totals);
  const W = 640, H = 220, L = 44, B = 22, T = 8;
  const slot = (W - L) / Math.max(1, shown.points.length);
  const bar = Math.max(2, slot * 0.7);
  const y = (v: number) => T + (H - T - B) * (1 - v / max);
  const first = shown.points[0]?.date ?? "";
  const last = shown.points[shown.points.length - 1]?.date ?? "";
  const unit = shown.granularity === "week" ? HOME.chart.week : HOME.chart.day;

  const toggle = (key: string) =>
    setOff((prev) => {
      const next = new Set(prev);
      if (next.has(key)) next.delete(key);
      else if (next.size < shown.groups.length - 1) next.add(key);
      return next;
    });

  return (
    <ChartWithTable
      title={HOME.chart.title}
      sentence={HOME.chart.sentence}
      summary={HOME.chart.summary(dayLabel(first), dayLabel(last))}
      hint="home.spendChart"
      table={{
        columns: [unit, ...shown.groups.map((g) => g.name), HOME.chart.total],
        rows: shown.points.map((p) => [dayLabel(p.date), ...shown.groups.map((g) => usd(p.values[g.key] ?? 0)), usd(shown.groups.reduce((s, g) => s + (p.values[g.key] ?? 0), 0))]),
      }}
    >
      <svg viewBox={`0 0 ${W} ${H}`} className="block h-auto w-full" aria-hidden>
        {[0, 0.5, 1].map((f) => (
          <g key={f}>
            <line x1={L} x2={W} y1={y(max * f)} y2={y(max * f)} stroke="var(--color-rule)" strokeWidth={1} />
            <text x={L - 6} y={y(max * f) + 4} textAnchor="end" fontSize="11" fill="var(--color-muted)">{usd(max * f, { compact: true })}</text>
          </g>
        ))}
        {shown.points.map((p, i) => {
          let acc = 0;
          return (
            <g key={p.date}>
              <title>{`${dayLabel(p.date)}: ${usd(totals[i])}`}</title>
              {groups.map((g) => {
                const v = p.values[g.key] ?? 0;
                const top = y(acc + v);
                const h = y(acc) - top;
                acc += v;
                const idx = shown.groups.findIndex((x) => x.key === g.key);
                return <rect key={g.key} x={L + i * slot + (slot - bar) / 2} y={top} width={bar} height={Math.max(0, h)} fill={colourOf(idx, g.key)} />;
              })}
            </g>
          );
        })}
        <text x={L} y={H - 6} fontSize="11" fill="var(--color-muted)">{dayLabel(first)}</text>
        <text x={W} y={H - 6} textAnchor="end" fontSize="11" fill="var(--color-muted)">{dayLabel(last)}</text>
      </svg>
      <ul aria-label={HOME.chart.legend} className="mt-3 flex flex-wrap gap-2">
        {shown.groups.map((g, i) => (
          <li key={g.key}>
            <button
              type="button"
              aria-pressed={!off.has(g.key)}
              onClick={() => toggle(g.key)}
              className="flex min-h-9 items-center gap-1.5 rounded-full border border-rule px-3 text-xs text-dim hover:bg-surface-2 aria-pressed:text-ink focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
            >
              <span aria-hidden className="h-2.5 w-2.5 rounded-sm" style={{ background: off.has(g.key) ? "transparent" : colourOf(i, g.key), border: `1.5px solid ${colourOf(i, g.key)}` }} />
              {g.name}
            </button>
          </li>
        ))}
      </ul>
    </ChartWithTable>
  );
}
