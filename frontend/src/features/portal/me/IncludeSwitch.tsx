import { useState } from "react";
import { cx, Panel, Skeleton } from "../../../ui/primitives";
import { ME } from "../copy";
import { Explain } from "../shared/Explain";
import { useDemoGuard } from "../demo/demoGuard";
import { useMyTeam, useSetIncludePersonal } from "./api";

/** "Include my personal projects in team totals": a real switch with its words, On or Off in text, and a status line. Off by default. */
export function IncludeSwitch({ orgId, demo }: { orgId: string; demo: boolean }) {
  const q = useMyTeam(orgId);
  const set = useSetIncludePersonal(orgId);
  const guard = useDemoGuard();
  const [failed, setFailed] = useState(false);
  if (q.isPending) return <Skeleton className="h-28 w-full" />;
  if (q.isError || !q.data) return <Panel className="p-4"><p role="alert" className="text-sm text-bad">{ME.includeFailed}</p></Panel>;
  const m = q.data;
  const total = m.projects.length;
  const counted = m.projects.filter((p) => p.counted).length;
  const on = total > 0 && counted === total;
  const blocked = m.team_id === null || total === 0 || demo;
  const flip = () => {
    if (guard()) return;
    setFailed(false);
    set.mutate({ projects: m.projects.filter((p) => p.counted === on).map((p) => p.project_id), count: !on }, { onError: () => setFailed(true) });
  };
  return (
    <Panel className="p-4" aria-label={ME.includeTitle} data-testid="include-card">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <h2 className="flex flex-wrap items-center gap-2 text-[15px] font-semibold text-ink">
            <span id="include-title">{ME.includeTitle}</span>
            <Explain id="me.include" about={ME.includeTitle} />
          </h2>
        </div>
        <div className="flex shrink-0 items-center gap-2">
          <span className="min-w-8 text-sm font-semibold text-ink" data-testid="include-state">{on ? ME.on : ME.off}</span>
          <button
            type="button"
            role="switch"
            aria-checked={on}
            aria-labelledby="include-title"
            disabled={blocked || set.isPending}
            onClick={flip}
            className={cx(
              "relative h-8 w-14 shrink-0 rounded-full border transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent disabled:cursor-not-allowed disabled:opacity-50",
              on ? "border-accent bg-accent" : "border-rule-strong bg-surface-3",
            )}
          >
            <span className={cx("absolute top-1 h-6 w-6 rounded-full bg-white shadow transition-all", on ? "left-7" : "left-1")} />
          </button>
        </div>
      </div>
      <p className="mt-2 text-sm text-dim" data-testid="consent-text">{ME.consent}</p>
      <p className="mt-2 text-sm font-semibold text-ink" data-testid="include-status">
        {m.team_id === null ? ME.includeNoTeam : total === 0 ? ME.includeNone : ME.includeStatus(counted, total, m.team_name ?? "your team")}
      </p>
      {failed && <p role="alert" className="mt-2 text-sm text-bad">{ME.includeFailed}</p>}
    </Panel>
  );
}
