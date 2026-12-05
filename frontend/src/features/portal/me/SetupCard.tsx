import { useState } from "react";
import { Button, Panel, Pill, Skeleton } from "../../../ui/primitives";
import { ME } from "../copy";
import { useConnectLine } from "../join/api";
import { SetupLine } from "../join/SetupLine";
import { Explain } from "../shared/Explain";

/** The one-line setup: shows the line (with a Mac, Windows and Linux toggle, a Copy button that says so when the browser refuses,
 *  and how to check and undo it), and a status that moves from waiting to received. */
export function SetupCard({ orgId, received }: { orgId: string; received: boolean }) {
  const [open, setOpen] = useState<boolean | null>(null);
  const line = useConnectLine(orgId);
  const shown = open ?? !received;
  return (
    <Panel className="p-4" aria-label={ME.connectTitle} data-testid="setup-card">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="min-w-0">
          <h2 className="text-[15px] font-semibold text-ink">{ME.connectTitle}</h2>
          <p className="mt-1 flex flex-wrap items-center gap-2 text-[13px] text-dim" data-testid="connect-status">
            <span>{ME.statusLabel}:</span>
            {received ? <Pill tone="good">{ME.received}</Pill> : <Pill tone="warn">{ME.waiting}</Pill>}
            <Explain id={received ? "me.received" : "me.waiting"} about={ME.waiting} />
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Button variant={shown ? "secondary" : "primary"} aria-expanded={shown} onClick={() => setOpen(!shown)}>{shown ? ME.hide : ME.show}</Button>
          <Explain id="me.show" about={ME.show} />
        </div>
      </div>
      {shown && (
        <div className="mt-4">
          {line.isPending && <Skeleton className="h-24 w-full" />}
          {line.isError && <p role="alert" className="text-sm text-bad">We could not load your setup line. Nothing was lost.</p>}
          {line.data && <SetupLine command={line.data.command} />}
        </div>
      )}
    </Panel>
  );
}
