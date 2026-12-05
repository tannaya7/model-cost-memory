import { ADVISOR } from "../copy";
import { Explain } from "../shared/Explain";
import { StatTile } from "../shared/StatTile";
import { money } from "./derive";

export type SummaryNumbers = {
  today: number;
  ifSwitch: number;
  /** "advice" = our roll-up; "tries" = what the person picked in the table. */
  source: "advice" | "tries";
  working?: boolean;
};

/** Today, if you switch, and what you would save. Updates live as plans are picked. The saving is the only magenta. */
export function Summary({ n, headline, low, high, unseen }: { n: SummaryNumbers; headline: string; low: number | null; high: number | null; unseen: number | null }) {
  const save = n.today - n.ifSwitch;
  const less = save >= 0;
  const ends = low !== null && high !== null ? [Math.min(low, high), Math.max(low, high)] : null;
  const rangeText = !ends ? "" : less ? ADVISOR.tiles.range(money(ends[0]), money(ends[1])) : ADVISOR.tiles.range(money(-ends[1]), money(-ends[0])).replace(/ a month\.$/, " more a month.");
  return (
    <section aria-label="Summary" className="flex flex-col gap-3" data-testid="advisor-summary" data-source={n.source}>
      <p className="text-[13px] font-semibold text-dim" data-testid="advisor-summary-source">
        {n.source === "tries" ? ADVISOR.tiles.yourTries : ADVISOR.tiles.ourAdvice}
        {n.working && <span aria-live="polite" className="ml-2 font-normal">...</span>}
      </p>
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
        <StatTile label={ADVISOR.tiles.today} value={`${money(n.today)} ${ADVISOR.tiles.perMonth}`} includes={ADVISOR.includes} hint="advisor.today" />
        <StatTile label={ADVISOR.tiles.ifSwitch} value={`${money(n.ifSwitch)} ${ADVISOR.tiles.perMonth}`} includes={ADVISOR.includes} hint="advisor.ifSwitch" />
        <StatTile
          tone="save"
          label={less ? ADVISOR.tiles.save : ADVISOR.tiles.cost}
          value={`${money(Math.abs(save))} ${ADVISOR.tiles.perMonth}`}
          includes={`${money(Math.abs(save) * 12)} ${ADVISOR.tiles.perYear}. ${rangeText}`.trim()}
          hint="advisor.save"
        />
      </div>
      <div className="rounded-[12px] border border-accent-2/30 bg-accent-2/5 px-4 py-3" data-testid="advisor-headline">
        <p className="flex items-start gap-2 text-[15px] font-semibold text-ink">
          <span>{headline}</span>
          <Explain id="advisor.headline" about="the company total" />
        </p>
        {unseen !== null && unseen > 0 && (
          <p className="mt-1 flex items-start gap-2 text-[13px] text-dim">
            <span>{ADVISOR.unseen(money(unseen))}</span>
            <Explain id="advisor.unseen" about="the part that depends on use we cannot see" />
          </p>
        )}
        <p className="mt-1 flex items-start gap-2 text-[12px] text-muted">
          <span>{ADVISOR.estimate}</span>
          <Explain id="advisor.range" about="the range" />
        </p>
      </div>
    </section>
  );
}
