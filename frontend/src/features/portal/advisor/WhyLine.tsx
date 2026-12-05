import { useId, useState } from "react";
import { ADVISOR } from "../copy";
import { Explain } from "../shared/Explain";
import { isGrowthLine } from "./derive";

/** The reasons for a piece of advice, in plain words. The first reason and the growth line always show;
 *  "Show the numbers" opens the rest. Reasons are about the group, never about one person. */
export function WhyLine({ reasons, group }: { reasons: string[]; group: string }) {
  const [open, setOpen] = useState(false);
  const id = useId();
  const growth = reasons.find(isGrowthLine);
  const rest = reasons.filter((r) => !isGrowthLine(r));
  const [first, ...more] = rest;
  if (!reasons.length) return null;
  return (
    <div className="mt-2 flex flex-col gap-1.5 text-[13px] text-dim" data-why={group}>
      <p className="flex items-start gap-1.5">
        <span><span className="font-semibold text-ink">{ADVISOR.why}: </span>{first}</span>
        <Explain id="advisor.why" about={`${ADVISOR.why}, ${group}`} />
      </p>
      {growth && (
        <p className="flex items-start gap-1.5" data-growth>
          <span><span className="font-semibold text-ink">{ADVISOR.growth}: </span>{growth.replace(/^if use grows by a quarter,?\s*/i, "")}</span>
          <Explain id="advisor.growth" about={`${ADVISOR.growth}, ${group}`} />
        </p>
      )}
      {more.length > 0 && (
        <div>
          <span className="inline-flex items-center gap-1.5">
            <button
              type="button"
              aria-expanded={open}
              aria-controls={id}
              onClick={() => setOpen((o) => !o)}
              className="rounded font-semibold text-accent underline-offset-2 hover:underline focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
            >
              {open ? ADVISOR.hideNumbers : ADVISOR.showNumbers}
              <span className="sr-only"> for {group}</span>
            </button>
            <Explain id="advisor.numbers" about={`${ADVISOR.showNumbers}, ${group}`} />
          </span>
          {open && (
            <ul id={id} className="mt-1.5 list-disc pl-5">
              {more.map((r) => <li key={r}>{r}</li>)}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}
