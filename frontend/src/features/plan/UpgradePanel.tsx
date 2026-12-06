/** "Get Pro": what it adds, and how to get it. Nothing is paid here: the person asks, pays the service owner as told, and is switched. */
import { Button, Panel, PanelHeader } from "../../ui/primitives";
import { useAskForPro, usePlanRequest, useWithdrawRequest } from "./upgrade";

export function UpgradePanel({ projectId }: { projectId: string }) {
  const request = usePlanRequest(projectId);
  const ask = useAskForPro(projectId);
  const withdraw = useWithdrawRequest(projectId);
  const pending = request.data?.status === "pending";
  return (
    <Panel id="upgrade" className="scroll-mt-24 p-5 md:p-6" data-testid="upgrade-panel">
      <PanelHeader title="Get Pro" hint="This project is on the Free plan. Pro adds two things; everything else stays the same." />
      <ul className="mt-3 flex list-disc flex-col gap-1 pl-5 text-sm text-dim">
        <li><span className="font-semibold text-ink">Trials on new models.</span> We replay some of your past prompts on another model, within a spending cap you set, so you can test a cheaper model before you switch.</li>
        <li><span className="font-semibold text-ink">Your plan fee in real dollars.</span> If you pay a flat monthly fee, we share it across your AI tasks by how much each used.</li>
      </ul>
      {!pending ? (
        <div className="mt-4">
          <Button variant="primary" size="sm" disabled={request.isPending || ask.isPending} onClick={() => ask.mutate()}>{ask.isPending ? "Asking…" : "Ask for Pro"}</Button>
          <p className="mt-2 text-xs text-muted">Asking costs nothing and does not charge you. We tell you here how to pay.</p>
        </div>
      ) : (
        <div className="mt-4 flex flex-col gap-2 text-sm" role="status">
          <p className="font-semibold text-ink">Your request is in.</p>
          <ol className="flex list-decimal flex-col gap-1 pl-5 text-dim">
            <li>Pay as follows: <span className="text-ink" data-testid="pro-instructions">{request.data?.instructions}</span></li>
            <li>When your payment has been received, your project is switched to Pro by hand. This can take a little while.</li>
            <li>You will see a notice at the top of the page when it is done, and the two Pro features turn on.</li>
          </ol>
          <div><Button variant="ghost" size="sm" disabled={withdraw.isPending} onClick={() => withdraw.mutate()}>Cancel my request</Button></div>
        </div>
      )}
      {(ask.isError || request.isError) && (
        <p role="alert" className="mt-2 text-sm text-bad">{ask.error instanceof Error ? ask.error.message : "We could not check your request. Try again in a moment."}</p>
      )}
    </Panel>
  );
}
