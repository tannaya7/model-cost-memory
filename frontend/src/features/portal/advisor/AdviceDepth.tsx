import { useId, useState } from "react";
import { Pill, type Tone } from "../../../ui/primitives";
import { ADVISOR } from "../copy";
import { money } from "./derive";
import type { AdvisorRow, AdvisorSummary } from "./types";

const D = ADVISOR.depth;
const TONE: Record<string, Tone> = { change: "info", keep: "good", wait: "warn" };

/** The whole company in one strip: the possible saving a month, and how many groups to change, keep or check again later. */
export function CompanySummary({ summary }: { summary: AdvisorSummary }) {
  const low = Math.min(summary.saving_low_usd, summary.saving_high_usd);
  const high = Math.max(summary.saving_low_usd, summary.saving_high_usd);
  const none = Math.round(summary.saving_base_usd) === 0;
  const left = summary.groups_hidden + summary.groups_unknown;
  return (
    <section aria-label={D.summaryTitle} className="rounded-[12px] border border-accent-2/30 bg-accent-2/5 px-4 py-3" data-testid="advisor-company-summary">
      <h2 className="text-[13px] font-semibold text-dim">{D.summaryTitle}</h2>
      <p className="tabular mt-1 text-[22px] font-semibold text-ink" data-summary="saving">
        {none ? D.saveNone : summary.saving_base_usd > 0 ? `${D.save}: about ${money(summary.saving_base_usd)} a month` : `About ${money(-summary.saving_base_usd)} more a month`}
      </p>
      {!none && <p className="text-[13px] text-dim">{D.saveRange(money(low), money(high))}</p>}
      <ul className="mt-2 flex flex-wrap gap-x-6 gap-y-1 text-sm text-ink">
        <li data-summary="change"><span className="tabular font-semibold">{summary.groups_change}</span> {D.change}</li>
        <li data-summary="keep"><span className="tabular font-semibold">{summary.groups_keep}</span> {D.keep}</li>
        {summary.groups_wait > 0 && <li data-summary="wait"><span className="tabular font-semibold">{summary.groups_wait}</span> {D.wait}</li>}
      </ul>
      {left > 0 && <p className="mt-1 text-[12px] text-muted">{D.hiddenOrUnknown(left)}</p>}
    </section>
  );
}

/** Under each shown group's advice: change, keep or wait in a word, the next best plan, and "Why this advice" with the numbers. */
export function RowDepth({ row }: { row: AdvisorRow }) {
  const [open, setOpen] = useState(false);
  const id = useId();
  const b = row.breakdown;
  if (!row.verdict && !b && !row.next_best) return null;
  return (
    <div className="mt-2 flex flex-col gap-1.5 text-[13px] text-dim" data-depth={row.group_name}>
      {row.verdict && (
        <p className="flex flex-wrap items-center gap-2" data-verdict={row.verdict}>
          <Pill tone={TONE[row.verdict] ?? "info"}>{D.verdict[row.verdict] ?? row.verdict}</Pill>
          <span className="text-ink">{row.verdict_text}</span>
        </p>
      )}
      {row.next_best && <p data-next-best><span className="font-semibold text-ink">{D.nextBest}: </span>{row.next_best.text.replace(/^Next best:\s*/, "")}</p>}
      {b && (
        <div>
          <button
            type="button"
            aria-expanded={open}
            aria-controls={id}
            onClick={() => setOpen((o) => !o)}
            className="rounded font-semibold text-accent underline-offset-2 hover:underline focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
          >
            {open ? D.hideWhy : D.showWhy}
            <span className="sr-only"> for {row.group_name}</span>
          </button>
          {open && (
            <ul id={id} className="mt-1.5 list-disc pl-5" data-why-breakdown>
              {b.lines.map((l) => <li key={l}>{l}</li>)}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}
