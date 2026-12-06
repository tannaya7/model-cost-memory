import { Link } from "react-router-dom";
import { Pill } from "../../../ui/primitives";
import { MODELS } from "../copy";
import { Explain } from "../shared/Explain";
import { HiddenGroup } from "../shared/HiddenGroup";
import { shareOf, type Measure } from "./derive";
import { MixBar, toBar } from "./MixBar";
import type { ModelMixRow } from "./types";

const GRID = "md:grid md:grid-cols-[minmax(0,1fr)_minmax(0,3fr)_minmax(0,1.4fr)] md:items-start md:gap-4";

/** One row for each group: its mix of models and whether a smaller model may do part of the work. Group level only. */
export function MixTable({ rows, measure }: { rows: ModelMixRow[]; measure: Measure }) {
  return (
    <div data-testid="mix-table">
      <div className={`hidden border-b border-rule pb-2 text-[12px] font-semibold text-dim ${GRID}`}>
        <span>{MODELS.cols.group}</span>
        <span className="flex items-center gap-1.5">{MODELS.cols.mix}<Explain id="models.table" about={MODELS.cols.mix} /></span>
        <span className="flex items-center gap-1.5">{MODELS.cols.smaller}<Explain id="models.nudgeFlag" about={MODELS.cols.smaller} /></span>
      </div>
      <ul aria-label={MODELS.tableCaption} className="flex flex-col">
        {rows.map((r) =>
          r.status !== "shown" ? (
            <li key={r.group_id} className="border-b border-rule py-3 last:border-0" data-row={r.group_name} data-hidden-row>
              <HiddenGroup name={r.group_name} variant="row" />
            </li>
          ) : (
            <li key={r.group_id} className={`border-b border-rule py-3 last:border-0 ${GRID}`} data-row={r.group_name}>
              <h3 className="break-words text-[15px] font-semibold text-ink">{r.group_name}</h3>
              <div className="min-w-0 max-md:mt-2">
                <span className="mb-1 flex items-center gap-1.5 text-[12px] font-semibold text-dim md:hidden">{MODELS.cols.mix}<Explain id="models.share" about={`${MODELS.cols.mix}, ${r.group_name}`} /></span>
                <MixBar shares={toBar(r.models, (m) => shareOf(m, measure))} label={r.group_name} measure={measure} />
                <p className="mt-1.5 flex flex-wrap items-center gap-x-3 text-[12px]">
                  {[...r.models].filter((m) => m.model !== "Other").sort((a, b) => b.share_of_calls - a.share_of_calls).slice(0, 1).map((m) => (
                    <Link key={m.model} to="/models" className="font-semibold text-accent underline-offset-2 hover:underline">{MODELS.seeModel(m.model)}</Link>
                  ))}
                  <Explain id="models.details" about={`${MODELS.seeModels}, ${r.group_name}`} />
                </p>
              </div>
              <div className="min-w-0 max-md:mt-2">
                <span className="mb-1 flex items-center gap-1.5 text-[12px] font-semibold text-dim md:hidden">{MODELS.cols.smaller}<Explain id="models.nudgeFlag" about={`${MODELS.cols.smaller}, ${r.group_name}`} /></span>
                <span className="inline-flex items-center gap-1.5">
                  {r.nudge ? <Pill tone="info">{MODELS.flagMay}</Pill> : <Pill tone="good">{MODELS.flagMatched}</Pill>}
                  {!r.nudge && <Explain id="models.matched" about={`${MODELS.flagMatched}, ${r.group_name}`} />}
                </span>
              </div>
            </li>
          ),
        )}
      </ul>
    </div>
  );
}
