import { usd } from "../../../ui/format";
import { dayLabel } from "../shared/format";

export type Bar = { day: string; spend: number; calls: number };

/** A plain bar for each day. The table twin (Show as a table) carries the exact numbers. */
export function DayBars({ bars }: { bars: Bar[] }) {
  const max = Math.max(0.0001, ...bars.map((b) => b.spend));
  return (
    <div className="flex h-40 min-w-0 items-end gap-[2px] overflow-hidden" data-testid="day-bars">
      {bars.map((b) => (
        <div key={b.day} className="flex h-full min-w-0 flex-1 items-end" title={`${dayLabel(b.day)}: ${usd(b.spend)}`}>
          <div className="w-full rounded-t-[3px] bg-accent" style={{ height: `${Math.max(2, Math.round((b.spend / max) * 100))}%` }} />
        </div>
      ))}
    </div>
  );
}
