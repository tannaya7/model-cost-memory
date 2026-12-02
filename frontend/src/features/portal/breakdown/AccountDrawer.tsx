import { useEffect, useId, useRef } from "react";
import { Link } from "react-router-dom";
import { count, usd } from "../../../ui/format";
import { Button } from "../../../ui/primitives";
import { BREAKDOWN, SHARED } from "../copy";
import { Explain } from "../shared/Explain";
import { dayLabel, wholePct } from "../shared/format";
import { isShown } from "../tree/types";
import type { Line } from "./model";

/** One AI account opened from the table: its totals for the period and spend by week. Totals only, never people. */
export function AccountDrawer({ line, share, base, period, onClose }: { line: Line; share: number | null; base: string; period: string; onClose: () => void }) {
  const id = useId();
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    box.current?.querySelector<HTMLElement>("button")?.focus();
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [onClose]);
  const f = isShown(line.published) ? line.published.figures : null;
  return (
    <div className="fixed inset-0 z-40 flex justify-end bg-black/50" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div ref={box} role="dialog" aria-modal="true" aria-labelledby={id} className="panel flex h-full w-full max-w-md flex-col gap-4 overflow-y-auto rounded-none p-5">
        <div className="flex items-start justify-between gap-3">
          <h2 id={id} className="break-words text-[17px] font-semibold tracking-tight text-ink">{BREAKDOWN.drawerTitle(line.label)}</h2>
          <Button size="sm" variant="ghost" className="min-h-11 sm:min-h-8" onClick={onClose}>{BREAKDOWN.drawerClose}</Button>
        </div>
        <p className="flex items-start gap-2 text-sm text-dim"><span>{BREAKDOWN.drawerText}</span><Explain id="breakdown.account" about={line.label} /></p>
        {f && (
          <dl className="grid grid-cols-2 gap-3 text-sm">
            <div><dt className="text-[13px] font-semibold text-dim">Spend</dt><dd className="tabular text-xl font-semibold text-ink">{usd(f.cost_usd)}</dd><dd className="text-[12px] text-muted">{SHARED.atListPrice}</dd></div>
            <div><dt className="text-[13px] font-semibold text-dim">Calls</dt><dd className="tabular text-xl font-semibold text-ink">{count(f.calls)}</dd></div>
            <div className="col-span-2"><dt className="flex items-center gap-2 text-[13px] font-semibold text-dim">{BREAKDOWN.drawerShare}<Explain id="breakdown.shareShown" about={BREAKDOWN.drawerShare} /></dt><dd className="tabular text-ink">{share === null ? "–" : wholePct(share)}</dd></div>
          </dl>
        )}
        {line.published.series.length > 0 && (
          <div>
            <h3 className="text-[13px] font-semibold text-dim">{BREAKDOWN.drawerWeekly}</h3>
            <table className="mt-1 w-full text-left text-xs">
              <tbody className="tabular">
                {line.published.series.map((p) => (
                  <tr key={p.start} className="border-t border-rule"><th scope="row" className="py-1 font-medium text-ink">{dayLabel(p.start)}</th><td className="py-1 text-right text-dim">{usd(p.cost_usd)}</td></tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <Link to={`${base}/breakdown?by=team&period=${period}`} onClick={onClose} className="w-fit rounded text-sm font-semibold text-accent underline-offset-2 hover:underline">{BREAKDOWN.drawerSeeGroups}</Link>
      </div>
    </div>
  );
}
