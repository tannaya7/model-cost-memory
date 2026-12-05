/** A quiet "Health" section for one AI task: how many calls in the last 30 days showed a warning sign.
 *  Always says these are not a check on answers. Never styled or worded like a verdict. */
import { Panel, PanelHeader, Skeleton } from "../../ui/primitives";
import { useJobHealth } from "./useJobHealth";
import { HEALTH_FLAG_TEXT, HEALTH_NOT_A_CHECK, type HealthFlag } from "./types";

export function JobHealthCard({ job }: { job: string }) {
  const q = useJobHealth(job, 30);
  if (q.isError) return null; // optional extra: never an error box next to the verdict
  const h = q.data;
  const split = h ? (Object.keys(HEALTH_FLAG_TEXT) as HealthFlag[]).filter((f) => (h.by_flag[f] ?? 0) > 0) : [];
  return (
    <Panel className="p-5 md:p-6" data-testid="job-health">
      <PanelHeader title="Health" hint="The last 30 days" />
      <div className="mt-3 text-sm text-dim">
        {!h ? (
          <Skeleton className="h-10" />
        ) : (
          <>
            <p className="text-ink">
              {h.flagged === 0
                ? "No warning signs in the last 30 days."
                : `${h.flagged.toLocaleString("en")} of ${h.calls.toLocaleString("en")} calls had a warning sign in the last 30 days.`}
            </p>
            {split.length > 0 && (
              <ul className="mt-1.5 list-disc pl-5">
                {split.map((f) => <li key={f}>{HEALTH_FLAG_TEXT[f]}: {h.by_flag[f].toLocaleString("en")}</li>)}
              </ul>
            )}
            {h.api_errors_without_run > 0 && (
              <p className="mt-1.5">{h.api_errors_without_run.toLocaleString("en")} provider errors came before any answer, so they are not in the calls above.</p>
            )}
            <p className="mt-2 text-xs text-muted">{HEALTH_NOT_A_CHECK}</p>
          </>
        )}
      </div>
    </Panel>
  );
}
