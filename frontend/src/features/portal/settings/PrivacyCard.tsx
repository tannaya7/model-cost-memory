import { useState } from "react";
import { ApiError } from "../../../shared/api/apiFetch";
import { Button, Panel, Pill, Skeleton } from "../../../ui/primitives";
import { InlineConfirm } from "../../../ui/InlineConfirm";
import { SETTINGS } from "../copy";
import { Explain } from "../shared/Explain";
import { useDemoGuard } from "../demo/demoGuard";
import { usePrivacy, useSetPrivacy } from "./api";

/** Privacy mode. Protected groups is the default. Small company mode is the owner's choice and tells every person first.
 *  If the server cannot switch yet (answers "not built"), the switch stays off and says so. */
export function PrivacyCard({ orgId, isOwner }: { orgId: string; isOwner: boolean }) {
  const q = usePrivacy(orgId);
  const set = useSetPrivacy(orgId);
  const guard = useDemoGuard();
  const [asking, setAsking] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState(false);
  const notReady = q.error instanceof ApiError && q.error.status === 501;
  const mode = q.data?.mode ?? "protected";
  const target = mode === "small" ? "protected" : "small";
  const why = !isOwner ? SETTINGS.ownerOnly : notReady ? SETTINGS.notReady : null;
  const go = () => {
    if (guard()) return;
    set.mutate(target, {
      onSuccess: () => { setAsking(false); setDone(true); },
      onError: () => setError(SETTINGS.switchFailed),
    });
  };
  return (
    <Panel className="p-4" aria-label={SETTINGS.modeTitle} data-testid="privacy-card">
      <h2 className="flex items-center gap-2 text-[15px] font-semibold text-ink">{SETTINGS.modeTitle}<Explain id="settings.mode" about={SETTINGS.modeTitle} /></h2>
      {q.isPending && <Skeleton className="mt-3 h-20 w-full" />}
      {q.isError && !notReady && <p role="alert" className="mt-2 text-sm text-bad">We could not load this. Nothing was lost.</p>}
      {(q.data || notReady) && (
        <>
          <div className="mt-3 grid gap-3 md:grid-cols-2">
            <div className="rounded-[12px] border border-rule p-3" data-mode="protected">
              <p className="flex items-center gap-2 text-sm font-semibold text-ink">{SETTINGS.modeProtected}<Explain id="settings.protected" about={SETTINGS.modeProtected} />{mode === "protected" && <Pill tone="good">In use</Pill>}</p>
              <p className="mt-1 text-sm text-dim">{SETTINGS.protectedText}</p>
            </div>
            <div className="rounded-[12px] border border-rule p-3" data-mode="small">
              <p className="flex items-center gap-2 text-sm font-semibold text-ink">{SETTINGS.modeSmall}<Explain id="settings.small" about={SETTINGS.modeSmall} />{mode === "small" && <Pill tone="warn">In use</Pill>}</p>
              <p className="mt-1 text-sm text-dim">{SETTINGS.smallText}</p>
            </div>
          </div>
          <p className="mt-3 text-sm font-semibold text-ink" data-testid="mode-now">{SETTINGS.nowOn(mode === "small" ? SETTINGS.modeSmall : SETTINGS.modeProtected)}</p>
          {q.data?.reaccept_needed && <p className="mt-1 text-sm text-warn">{SETTINGS.reaccept}</p>}
          <h3 className="mt-3 text-sm font-semibold text-ink">{SETTINGS.changesTitle}</h3>
          <ul className="mt-1 list-disc pl-5 text-sm text-dim">{SETTINGS.changes.map((c) => <li key={c}>{c}</li>)}</ul>
          <div className="mt-3 flex flex-wrap items-center gap-2">
            <Button variant="secondary" disabled={Boolean(why)} onClick={() => { setAsking(true); setError(null); }} aria-describedby={why ? "privacy-why" : undefined}>
              {target === "small" ? SETTINGS.switchSmall : SETTINGS.switchBack}
            </Button>
            <Explain id="settings.ownerOnly" about={SETTINGS.modeTitle} />
          </div>
          {why && <p id="privacy-why" className="mt-2 text-sm text-dim" data-testid="privacy-why">{why}</p>}
          {asking && (
            <InlineConfirm label={SETTINGS.modeTitle} confirmLabel={SETTINGS.confirmYes} cancelLabel={SETTINGS.confirmNo} busy={set.isPending} error={error} onConfirm={go} onCancel={() => setAsking(false)}>
              {target === "small" ? SETTINGS.confirmSmall : SETTINGS.confirmBack}
            </InlineConfirm>
          )}
          {done && <p role="status" className="mt-2 text-sm text-ok">{SETTINGS.switched}</p>}
        </>
      )}
    </Panel>
  );
}
