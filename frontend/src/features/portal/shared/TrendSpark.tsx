import { usd } from "../../../ui/format";

export type TrendPoints = { points: Array<{ day: string; spend_usd: number; calls?: number }>; spike: boolean; note?: string | null };

const W = 120;
const H = 28;
const PAD = 3;

/** A small line of a group's spend over the last 14 days. Only for a group that was handed a trend (the server decides who gets one).
 *  The last 3 days are drawn in magenta when the group is higher than usual. The words under the picture are the text version. */
export function TrendSpark({ trend, className = "", showWords = false }: { trend?: TrendPoints | null; className?: string; showWords?: boolean }) {
  const pts = trend?.points ?? [];
  if (!trend || pts.length < 2) return null;
  const values = pts.map((p) => (Number.isFinite(p.spend_usd) ? p.spend_usd : 0));
  const top = Math.max(...values, 0.01);
  const x = (i: number) => PAD + (i * (W - 2 * PAD)) / (values.length - 1);
  const y = (v: number) => H - PAD - (v / top) * (H - 2 * PAD);
  const path = (from: number, to: number) => values.slice(from, to + 1).map((v, i) => `${i === 0 ? "M" : "L"}${x(from + i).toFixed(1)} ${y(v).toFixed(1)}`).join(" ");
  const cut = Math.max(0, values.length - 3);
  const label = `Spend over the last ${values.length} days: from ${usd(values[0])} to ${usd(values[values.length - 1])} a day${trend.spike ? ". The last 3 days are higher than usual." : "."}`;
  return (
    <span data-part="trend" className={`inline-flex flex-col gap-0.5 ${className}`}>
      <svg role="img" aria-label={label} viewBox={`0 0 ${W} ${H}`} width={W} height={H} className="max-w-full">
        <title>{label}</title>
        <path d={path(0, trend.spike ? cut : values.length - 1)} fill="none" stroke="var(--color-accent)" strokeWidth={1.75} strokeLinejoin="round" strokeLinecap="round" />
        {trend.spike && <path data-part="trend-spike" d={path(cut, values.length - 1)} fill="none" stroke="var(--color-accent-2)" strokeWidth={2.5} strokeLinejoin="round" strokeLinecap="round" />}
        <circle cx={x(values.length - 1)} cy={y(values[values.length - 1])} r={2.5} fill={trend.spike ? "var(--color-accent-2)" : "var(--color-accent)"} />
      </svg>
      {showWords && <span className="text-[12px] text-dim">{label}</span>}
    </span>
  );
}
