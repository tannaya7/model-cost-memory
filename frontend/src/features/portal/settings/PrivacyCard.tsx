import { useState } from "react";
import { ApiError } from "../../../shared/api/apiFetch";
import { Button, Panel, Pill, Skeleton } from "../../../ui/primitives";
import { InlineConfirm } from "../../../ui/InlineConfirm";
import { SETTINGS } from "../copy";
import { Explain } from "../shared/Explain";
import { useDemoGuard } from "../demo/demoGuard";
import { usePrivacy, useSetPrivacy } from "./api";

type Mode = "protected" | "small";
const MINS = [3, 4, 5];
const WAITS = Array.from({ length: 15 }, (_, i) => i);
const pick = "rounded-[10px] border border-rule bg-surface px-3 py-2 text-sm text-ink focus:outline-none focus:ring-2 focus:ring-accent/40";
const dateOf = (iso: string) => new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "long", year: "numeric" });

/** Privacy mode. Protected groups is the default. Small company mode is the owner's request: it waits for everyone to accept
 *  a new notice, and the stricter rules keep deciding every number until then. Admins read it; only the owner changes it. */
export function PrivacyCard({ orgId, isOwner }: { orgId: string; isOwner: boolean }) {
  const q = usePrivacy(orgId);
  const set = useSetPrivacy(orgId);
  const guard = useDemoGuard();
  const [asking, setAsking] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState(false);
  const [choice, setChoice] = useState<Mode | null>(null);
  const [minPick, setMinPick] = useState<number | null>(null);
  const [waitPick, setWaitPick] = useState<number | null>(null);
  const notReady = q.error instanceof ApiError && q.error.status === 501;
  const d = q.data;
  const mode: Mode = d?.mode ?? "protected";
  const pending = d?.pending_mode ?? null;
  const target: Mode = choice ?? pending ?? (mode === "small" ? "protected" : "small");
  const min = minPick ?? d?.pending_min_group ?? (d?.mode === "small" ? d.min_group : 3);
  const wait = waitPick ?? d?.grace_days ?? 0;
  const same = target === mode && !pending && (target === "protected" || min === d?.min_group);
  const why = !isOwner ? SETTINGS.adminNote : notReady ? SETTINGS.notReady : same ? SETTINGS.nothingToChange : null;
  const asksForWait = target === "small" && mode !== "small";
  const label = target === "protected" ? SETTINGS.switchBack : asksForWait ? SETTINGS.switchSmall : SETTINGS.changeMin(min);
  const go = () => {
    if (guard()) return;
    const change = target === "protected" ? { mode: target } : { mode: target, min_group: min, grace_days: asksForWait ? wait : 0 };
    set.mutate(change, {
      onSuccess: () => { setAsking(false); setDone(true); setChoice(null); },
      onError: () => setError(SETTINGS.switchFailed),
    });
  };
  const name = (m: Mode) => (m === "small" ? SETTINGS.modeSmall : SETTINGS.modeProtected);
  return (
    <Panel className="p-4" aria-label={SETTINGS.modeTitle} data-testid="privacy-card">
      <h2 className="flex items-center gap-2 text-[15px] font-semibold text-ink">{SETTINGS.modeTitle}<Explain id="settings.mode" about={SETTINGS.modeTitle} /></h2>
      {q.isPending && <Skeleton className="mt-3 h-20 w-full" />}
      {q.isError && !notReady && <p role="alert" className="mt-2 text-sm text-bad">We could not load this. Nothing was lost.</p>}
      {(d || notReady) && (
        <>
          <div className="mt-3 grid gap-3 md:grid-cols-2">
            <div className="rounded-[12px] border border-rule p-3" data-mode="protected">
              <p className="flex flex-wrap items-center gap-2 text-sm font-semibold text-ink">{SETTINGS.modeProtected}<Explain id="settings.protected" about={SETTINGS.modeProtected} />{mode === "protected" && <Pill tone="good">In use</Pill>}{pending === "protected" && <Pill tone="warn">Waiting</Pill>}</p>
              <p className="mt-1 text-sm text-dim">{SETTINGS.protectedText}</p>
            </div>
            <div className="rounded-[12px] border border-rule p-3" data-mode="small">
              <p className="flex flex-wrap items-center gap-2 text-sm font-semibold text-ink">{SETTINGS.modeSmall}<Explain id="settings.small" about={SETTINGS.modeSmall} />{mode === "small" && <Pill tone="warn">In use</Pill>}{pending === "small" && <Pill tone="warn">Waiting</Pill>}</p>
              <p className="mt-1 text-sm text-dim">{SETTINGS.smallText}</p>
            </div>
          </div>
          <p className="mt-3 text-sm font-semibold text-ink" data-testid="mode-now">{SETTINGS.nowOn(name(mode))}</p>
          {d?.explanation && <p className="mt-1 text-sm text-dim" data-testid="mode-explanation">{d.explanation}</p>}
          {pending && (
            <div className="mt-3 rounded-[12px] border border-warn p-3" data-testid="pending">
              <h3 className="text-sm font-semibold text-ink">{SETTINGS.pendingTitle}</h3>
              <p className="mt-1 text-sm text-dim">{SETTINGS.pendingText(name(pending))}</p>
              {typeof d?.still_to_accept === "number" && (
                <p className="mt-1 flex items-center gap-2 text-sm font-semibold text-ink" data-testid="still-count">{SETTINGS.stillCount(d.still_to_accept)}<Explain id="settings.stillToAccept" about={SETTINGS.pendingTitle} /></p>
              )}
              <p className="mt-1 flex items-center gap-2 text-sm text-dim" data-testid="starts-by">{d?.starts_by ? SETTINGS.startsBy(dateOf(d.starts_by)) : SETTINGS.startsWhenAll}<Explain id="settings.startsBy" about={SETTINGS.pendingTitle} /></p>
              {d?.pending_note && <p className="mt-1 text-sm text-dim">{d.pending_note}</p>}
            </div>
          )}
          {d?.reaccept_needed && !pending && <p className="mt-1 text-sm text-warn">{SETTINGS.reaccept}</p>}
          <h3 className="mt-3 text-sm font-semibold text-ink">{SETTINGS.changesTitle}</h3>
          <ul className="mt-1 list-disc pl-5 text-sm text-dim">{SETTINGS.changes.map((c) => <li key={c}>{c}</li>)}</ul>
          {isOwner && !notReady && (
            <fieldset className="mt-3 flex flex-col gap-3 border-0 p-0" data-testid="owner-switch">
              <legend className="flex items-center gap-2 text-sm font-semibold text-ink">{SETTINGS.choiceLabel}<Explain id="settings.choice" about={SETTINGS.choiceLabel} /></legend>
              <div role="radiogroup" aria-label={SETTINGS.choiceLabel} className="flex flex-wrap gap-4 text-sm text-ink">
                {(["protected", "small"] as Mode[]).map((m) => (
                  <label key={m} className="flex items-center gap-2">
                    <input type="radio" name="privacy-choice" checked={target === m} onChange={() => { setChoice(m); setAsking(false); setDone(false); }} />
                    {name(m)}
                  </label>
                ))}
              </div>
              {target === "small" && (
                <div className="flex flex-wrap items-start gap-4">
                  <label className="flex flex-col gap-1 text-xs font-semibold text-muted">
                    <span className="flex items-center gap-2">{SETTINGS.minLabel}<Explain id="settings.minGroup" about={SETTINGS.minLabel} /></span>
                    <select aria-label={SETTINGS.minLabel} className={pick} value={min} onChange={(e) => { setMinPick(Number(e.target.value)); setAsking(false); }}>
                      {MINS.map((n) => <option key={n} value={n}>{SETTINGS.minOption(n)}</option>)}
                    </select>
                  </label>
                  {asksForWait && (
                    <label className="flex flex-col gap-1 text-xs font-semibold text-muted">
                      <span className="flex items-center gap-2">{SETTINGS.waitLabel}<Explain id="settings.waitDays" about={SETTINGS.waitLabel} /></span>
                      <select aria-label={SETTINGS.waitLabel} className={pick} value={wait} onChange={(e) => { setWaitPick(Number(e.target.value)); setAsking(false); }}>
                        {WAITS.map((n) => <option key={n} value={n}>{SETTINGS.waitOption(n)}</option>)}
                      </select>
                      <span className="font-normal text-dim" data-testid="wait-note">{wait === 0 ? SETTINGS.waitZero : SETTINGS.waitSome(wait)}</span>
                    </label>
                  )}
                </div>
              )}
            </fieldset>
          )}
          {isOwner && (
            <div className="mt-3 flex flex-wrap items-center gap-2">
              <Button variant="secondary" disabled={Boolean(why)} onClick={() => { setAsking(true); setError(null); setDone(false); }} aria-describedby={why ? "privacy-why" : undefined}>{label}</Button>
              <Explain id="settings.review" about={label} />
            </div>
          )}
          {why && <p id="privacy-why" className="mt-2 text-sm text-dim" data-testid="privacy-why">{why}</p>}
          {asking && !why && (
            <InlineConfirm label={SETTINGS.modeTitle} confirmLabel={target === "protected" ? SETTINGS.confirmYes : asksForWait ? SETTINGS.confirmAskYes : SETTINGS.confirmYes} cancelLabel={SETTINGS.confirmNo} busy={set.isPending} error={error} onConfirm={go} onCancel={() => setAsking(false)}>
              {target === "protected" ? SETTINGS.confirmBack : asksForWait ? SETTINGS.confirmAsk(min, wait) : SETTINGS.confirmStricter(min)}
            </InlineConfirm>
          )}
          {done && <p role="status" className="mt-2 text-sm text-ok">{pending || target === "small" && mode !== "small" ? SETTINGS.requested : SETTINGS.switched}</p>}
        </>
      )}
    </Panel>
  );
}
