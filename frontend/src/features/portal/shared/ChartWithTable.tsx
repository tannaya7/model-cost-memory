import { useId, useState, type ReactNode } from "react";
import { cx } from "../../../ui/primitives";
import { STATES, type HintKey } from "../copy";
import { Explain } from "./Explain";

export type TwinTable = { columns: string[]; rows: Array<Array<ReactNode>> };

/**
 * A chart and its table twin. A sentence above says what the chart shows, a hint explains it,
 * and "Show as a table" swaps the chart for the same numbers in plain rows. The chart carries a
 * one-sentence label for screen readers. `hint` and `sentence` are required on purpose.
 */
export function ChartWithTable({
  title,
  sentence,
  summary,
  hint,
  table,
  children,
  className,
}: {
  title: string;
  /** What the chart shows, in one plain sentence ("Each bar is one day..."). */
  sentence: string;
  /** What a screen reader hears for the picture. */
  summary: string;
  hint: HintKey;
  table: TwinTable;
  children: ReactNode;
  className?: string;
}) {
  const [asTable, setAsTable] = useState(false);
  const bodyId = useId();
  return (
    <figure className={cx("m-0 flex min-w-0 flex-col gap-3", className)} data-chart={title}>
      <div className="flex flex-wrap items-start justify-between gap-2">
        <figcaption className="min-w-0">
          <span className="flex items-center gap-2">
            <span className="text-[15px] font-semibold tracking-tight text-ink">{title}</span>
            <Explain id={hint} about={title} />
          </span>
          <span className="mt-0.5 block text-[13px] text-dim">{sentence}</span>
        </figcaption>
        <button
          type="button"
          aria-pressed={asTable}
          aria-controls={bodyId}
          onClick={() => setAsTable((v) => !v)}
          className="min-h-11 rounded-[10px] border border-rule px-3 text-xs font-semibold text-dim transition-colors hover:bg-surface-2 hover:text-ink focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent sm:min-h-8"
        >
          {asTable ? STATES.showChart : STATES.showTable}
        </button>
      </div>
      <div id={bodyId} className="min-w-0">
        {asTable ? (
          <div className="max-h-80 overflow-auto rounded-[12px] border border-rule">
            <table className="w-full border-collapse text-left text-xs">
              <caption className="sr-only">{summary}</caption>
              <thead className="sticky top-0 bg-surface-2">
                <tr>
                  {table.columns.map((c) => (
                    <th key={c} scope="col" className="px-3 py-2 font-semibold text-muted">{c}</th>
                  ))}
                </tr>
              </thead>
              <tbody className="tabular">
                {table.rows.map((row, i) => (
                  <tr key={i} className="border-t border-rule">
                    {row.map((cell, j) => (j === 0 ? <th key={j} scope="row" className="px-3 py-1.5 text-left font-medium text-ink">{cell}</th> : <td key={j} className="px-3 py-1.5 text-dim">{cell}</td>))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <div role="img" aria-label={summary}>{children}</div>
        )}
      </div>
    </figure>
  );
}
