/** For the server owner only: the projects that asked for Pro. Switch one after you have been paid outside the app. */
import { Button, Panel, PanelHeader } from "../../ui/primitives";
import { useSwitchToPro, useWaitingRequests } from "./upgrade";

export function WaitingForPro() {
  const waiting = useWaitingRequests();
  const sw = useSwitchToPro();
  if (!waiting.data?.owner) return null;
  const items = waiting.data.items;
  return (
    <Panel className="p-5 md:p-6" data-testid="waiting-for-pro">
      <PanelHeader title="Waiting for Pro" hint="Only you see this. Switch a project once you have been paid outside the app; its owner then sees a notice." />
      {items.length === 0 ? (
        <p className="mt-3 text-sm text-dim">No one is waiting for Pro.</p>
      ) : (
        <ul className="mt-3 flex flex-col divide-y divide-rule text-sm">
          {items.map((r) => (
            <li key={r.project_id} className="flex flex-wrap items-center justify-between gap-3 py-2.5">
              <span>
                <span className="font-semibold text-ink">{r.project_name}</span>
                <span className="block text-xs text-muted">Asked by {r.requester_email ?? "someone whose account was deleted"} on {new Date(r.requested_at).toLocaleDateString()}</span>
              </span>
              <Button size="sm" variant="secondary" disabled={sw.isPending} onClick={() => sw.mutate(r.project_id)}>Switch to Pro</Button>
            </li>
          ))}
        </ul>
      )}
      {sw.isError && <p role="alert" className="mt-2 text-sm text-bad">We could not switch it. Try again in a moment.</p>}
    </Panel>
  );
}
