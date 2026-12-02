import { useMemo, useState } from "react";
import type { HintKey } from "../copy";
import { BREAKDOWN } from "../copy";
import { ChartWithTable } from "../shared/ChartWithTable";
import { dayLabel } from "../shared/format";

export type ChartSeries = { key: string; name: string; values: Record<string, number>; muted?: boolean };

const COLOURS = ["var(--series-1)", "var(--series-2)", "var(--series-3)", "var(--series-4)", "var(--series-5)"];
const colourOf = (i: number, muted?: boolean) => (muted ? "var(--color-muted)" : COLOURS[i % COLOURS.length]);

/** A round number at or above the biggest bar, so the scale always starts at zero and ends on a tidy figure. */
export function niceMax(max: number): number {
  if (max <= 0) return 1;
  const pow = Math.pow(10, Math.floor(Math.log10(max)));
  const f = max / pow;
  return (f <= 1 ? 1 : f <= 2 ? 2 : f <= 5 ? 5 : 10) * pow;
}

/**
 * Bars over time, stacked by group, with a table twin and a legend that shows or hides a group.
 * The scale is linear and starts at zero. Colours come from the theme (series tokens), and every group is also a name in the legend and the table,
 * so colour is never the only clue. `onOpen` makes a bar segment clickable (it opens that group).
 */
export function StackedChart({
  title,
  sentence,
  summary,
  hint,
  buckets,
  series,
  format,
  unit,
  onOpen,
}: {
  title: string;
  sentence: string;
  summary: string;
  hint: HintKey;
  /** The first day of each bar, oldest first. */
  buckets: string[];
  series: ChartSeries[];
  format: (n: number) => string;
  /** The word for one bar in the table's first column: "Week" or "Day". */
  unit: string;
  onOpen?: (key: string) => void;
}) {
  const [off, setOff] = useState<Set<string>>(new Set());
  const on = useMemo(() => series.filter((s) => !off.has(s.key)), [series, off]);
  const totals = buckets.map((b) => on.reduce((sum, s) => sum + (s.values[b] ?? 0), 0));
  const top = niceMax(Math.max(0, ...totals));
  const W = 640, H = 220, L = 52, B = 22, T = 8;
  const slot = (W - L) / Math.max(1, buckets.length);
  const bar = Math.max(3, Math.min(48, slot * 0.7));
  const y = (v: number) => T + (H - T - B) * (1 - v / top);
  const first = buckets[0] ?? "";
  const last = buckets[buckets.length - 1] ?? "";

  const toggle = (key: string) =>
    setOff((prev) => {
      const next = new Set(prev);
      if (next.has(key)) next.delete(key);
      else if (next.size < series.length - 1) next.add(key);
      return next;
    });

  return (
    <ChartWithTable
      title={title}
      sentence={sentence}
      summary={summary}
      hint={hint}
      table={{
        columns: [unit, ...series.map((s) => s.name)],
        rows: buckets.map((b) => [dayLabel(b), ...series.map((s) => format(s.values[b] ?? 0))]),
      }}
    >
      <svg viewBox={`0 0 ${W} ${H}`} className="block h-auto w-full" aria-hidden data-scale-top={top}>
        {[0, 0.5, 1].map((f) => (
          <g key={f}>
            <line x1={L} x2={W} y1={y(top * f)} y2={y(top * f)} stroke="var(--color-rule)" strokeWidth={1} />
            <text x={L - 6} y={y(top * f) + 4} textAnchor="end" fontSize="11" fill="var(--color-muted)">{format(top * f)}</text>
          </g>
        ))}
        {buckets.map((b, i) => {
          let acc = 0;
          return (
            <g key={b}>
              {on.map((s) => {
                const v = s.values[b] ?? 0;
                const topY = y(acc + v);
                const h = y(acc) - topY;
                acc += v;
                const idx = series.findIndex((x) => x.key === s.key);
                return (
                  <rect
                    key={s.key}
                    x={L + i * slot + (slot - bar) / 2}
                    y={topY}
                    width={bar}
                    height={Math.max(0, h)}
                    fill={colourOf(idx, s.muted)}
                    onClick={onOpen && !s.muted ? () => onOpen(s.key) : undefined}
                    className={onOpen && !s.muted ? "cursor-pointer" : undefined}
                  >
                    <title>{`${dayLabel(b)}, ${s.name}: ${format(v)}${totals[i] > 0 ? `, ${Math.round((v / totals[i]) * 100)}% of the bar` : ""}`}</title>
                  </rect>
                );
              })}
            </g>
          );
        })}
        <text x={L} y={H - 6} fontSize="11" fill="var(--color-muted)">{first ? dayLabel(first) : ""}</text>
        <text x={W} y={H - 6} textAnchor="end" fontSize="11" fill="var(--color-muted)">{last ? dayLabel(last) : ""}</text>
      </svg>
      <ul aria-label={BREAKDOWN.legend} className="mt-3 flex flex-wrap gap-2">
        {series.map((s, i) => (
          <li key={s.key}>
            <button
              type="button"
              aria-pressed={!off.has(s.key)}
              onClick={() => toggle(s.key)}
              className="flex min-h-11 items-center gap-1.5 rounded-full border border-rule px-3 text-xs text-dim hover:bg-surface-2 aria-pressed:text-ink focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent sm:min-h-9"
            >
              <span aria-hidden className="h-2.5 w-2.5 rounded-sm" style={{ background: off.has(s.key) ? "transparent" : colourOf(i, s.muted), border: `1.5px solid ${colourOf(i, s.muted)}` }} />
              {s.name}
            </button>
          </li>
        ))}
      </ul>
    </ChartWithTable>
  );
}
