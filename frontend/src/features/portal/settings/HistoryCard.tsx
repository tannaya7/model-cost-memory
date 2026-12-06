import { useState } from "react";
import { Button, Panel, Skeleton } from "../../../ui/primitives";
import { SETTINGS } from "../copy";
import { Explain } from "../shared/Explain";
import { ErrorPanel } from "../shared/StatePanels";
import { useHistory, type HistoryEvent } from "./api";

/** "export.breakdown" becomes "Export breakdown": plain words from the label, never the details. */
export const plainAction = (a: string) => {
  const s = a.replace(/[._]+/g, " ").trim();
  return s.charAt(0).toUpperCase() + s.slice(1);
};
const when = (iso: string) => new Date(iso).toLocaleString("en", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });

function Line({ e }: { e: HistoryEvent }) {
  return (
    <li className="flex flex-wrap items-baseline gap-x-3 gap-y-0.5 border-t border-rule py-2 text-sm first:border-t-0">
      <span className="tabular w-32 shrink-0 text-[13px] text-dim">{when(e.at)}</span>
      <span className="min-w-0 break-words text-ink">{plainAction(e.action)}{e.target ? `: ${e.target}` : ""} <span className="text-dim">{SETTINGS.historyBy(e.actor ?? SETTINGS.someone)}</span></span>
    </li>
  );
}

/** History: what happened in the company, newest first. Labels and names only. */
export function HistoryCard({ orgId }: { orgId: string }) {
  const q = useHistory(orgId);
  const [all, setAll] = useState(false);
  const rows = [...(q.data ?? [])].sort((a, b) => b.at.localeCompare(a.at));
  return (
    <Panel className="p-4" aria-label={SETTINGS.historyTitle} data-testid="history-card">
      <h2 className="flex items-center gap-2 text-[15px] font-semibold text-ink">{SETTINGS.historyTitle}<Explain id="settings.history" about={SETTINGS.historyTitle} /></h2>
      <p className="mt-1 text-sm text-dim">{SETTINGS.historyIntro} {SETTINGS.historyNever}</p>
      {q.isPending && <Skeleton className="mt-3 h-24 w-full" />}
      {q.isError && <div className="mt-3"><ErrorPanel error={q.error} onRetry={() => void q.refetch()} /></div>}
      {q.data && rows.length === 0 && <p className="mt-3 text-sm text-dim">{SETTINGS.historyEmpty}</p>}
      {rows.length > 0 && (
        <>
          <ul className="mt-3">{(all ? rows : rows.slice(0, 20)).map((e) => <Line key={e.event_id} e={e} />)}</ul>
          {!all && rows.length > 20 && <Button className="mt-2" size="sm" onClick={() => setAll(true)}>{SETTINGS.historyMore}</Button>}
        </>
      )}
    </Panel>
  );
}
