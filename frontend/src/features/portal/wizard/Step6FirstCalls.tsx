import { useEffect, useRef, useState } from "react";
import { Button, Panel, Pill } from "../../../ui/primitives";
import { useToast } from "../../../ui/Toast";
import { WIZARD } from "../copy";
import { copyText } from "../join/clipboard";
import { useOnboarding } from "../people/hooks";
import type { OnboardingBand, OnboardingOutRow } from "../people/types";
import { Explain } from "../shared/Explain";
import { ErrorPanel, LoadingPanel } from "../shared/StatePanels";

const S = WIZARD.s6;
const BAND: Record<OnboardingBand, string> = { none: S.none, some: S.some, all: S.all };

/** Sample values for the sample company: the real component with made-up answers. */
export const SAMPLE_ONBOARDING: OnboardingOutRow[] = [
  { group_id: "s1", group_name: "Tech", invited: "all", joined: "all", connected: "all", invited_count: 8, joined_count: 8, connected_count: 7 },
  { group_id: "s2", group_name: "Product", invited: "all", joined: "some", connected: "some", invited_count: 5, joined_count: 4, connected_count: 2 },
  { group_id: "s3", group_name: "Design", invited: "some", joined: "none", connected: "none" },
];

/** A count is shown only when the server sent one AND 5 or more were invited, so a small group never shows a number. */
function cell(row: OnboardingOutRow, key: "invited" | "joined" | "connected"): string {
  const n = row[`${key}_count` as const];
  const invited = row.invited_count;
  if (typeof n === "number" && typeof invited === "number" && invited >= 5) return String(n);
  return BAND[row[key]];
}
export function firstCall(row: OnboardingOutRow): "received" | "waiting" | "notYet" {
  if (row.first_call === true || row.connected !== "none") return "received";
  return row.invited === "none" ? "notYet" : "waiting";
}

/** A6: a table that updates by itself, one row per group, with yes or no only for small groups. */
export function Step6FirstCalls({ orgId, demo, command, helpAfterMs = 600_000 }: { orgId: string; demo: boolean; command: string; helpAfterMs?: number }) {
  const q = useOnboarding(orgId, !demo);
  const toast = useToast();
  const [copied, setCopied] = useState<"idle" | "ok" | "failed">("idle");
  const [late, setLate] = useState(false);
  const started = useRef(Date.now());
  const rows = demo ? SAMPLE_ONBOARDING : Array.isArray(q.data?.groups) ? q.data.groups : null;
  const anyReceived = (rows ?? []).some((r) => firstCall(r) === "received");
  useEffect(() => {
    if (demo || anyReceived) { setLate(false); return; }
    const t = setTimeout(() => setLate(true), Math.max(0, helpAfterMs - (Date.now() - started.current)));
    return () => clearTimeout(t);
  }, [demo, anyReceived, helpAfterMs]);

  const remind = async () => {
    const ok = await copyText(S.reminder(command));
    setCopied(ok ? "ok" : "failed");
    if (ok) toast({ message: S.reminderCopied });
  };

  if (!demo && q.isPending) return <LoadingPanel shape="list" />;
  if (!demo && q.isError && !rows) return <ErrorPanel error={q.error} onRetry={() => void q.refetch()} />;
  return (
    <div className="flex min-w-0 flex-col gap-4" data-testid="first-calls">
      {!demo && q.isError && <p role="note" className="text-sm text-dim">{S.loadError}</p>}
      {rows && rows.length === 0 && <p className="text-sm text-dim">{S.empty}</p>}
      {rows && rows.length > 0 && (
        <>
          <div className="hidden grid-cols-[minmax(0,1.4fr)_repeat(3,minmax(0,1fr))_minmax(0,1.2fr)] gap-2 px-3 text-xs font-semibold text-dim md:grid">
            <span>{S.group}</span><span>{S.invited}</span><span>{S.joined}</span><span>{S.connected}</span>
            <span className="flex items-center gap-1">{S.firstCall}<Explain id="wizard.firstCall" about={S.firstCall} /></span>
          </div>
          <ul className="flex flex-col gap-2">
            {rows.map((r) => {
              const f = firstCall(r);
              return (
                <li key={r.group_id} data-group-row={r.group_name} className="grid min-w-0 grid-cols-2 items-center gap-2 rounded-[10px] border border-rule px-3 py-2 text-sm md:grid-cols-[minmax(0,1.4fr)_repeat(3,minmax(0,1fr))_minmax(0,1.2fr)]">
                  <span className="col-span-2 break-words font-medium md:col-span-1">{r.group_name}</span>
                  <span><span className="text-xs text-dim md:hidden">{S.invited}: </span>{cell(r, "invited")}</span>
                  <span><span className="text-xs text-dim md:hidden">{S.joined}: </span>{cell(r, "joined")}</span>
                  <span><span className="text-xs text-dim md:hidden">{S.connected}: </span>{cell(r, "connected")}</span>
                  <span><Pill tone={f === "received" ? "good" : f === "waiting" ? "warn" : "neutral"}>{S[f]}</Pill></span>
                </li>
              );
            })}
          </ul>
        </>
      )}
      <div className="flex flex-wrap items-center gap-2">
        <Button onClick={() => void remind()}>{S.remind}</Button>
        {copied === "ok" && <span role="status" className="text-[13px] text-ok">{S.reminderCopied}</span>}
        {copied === "failed" && <textarea readOnly rows={3} aria-label={S.remind} value={S.reminder(command)} onFocus={(e) => e.currentTarget.select()} className="w-full rounded-[10px] border border-rule bg-surface px-3 py-2 text-sm" />}
      </div>
      <p className="text-sm text-dim">{S.updates}</p>
      {late && (
        <Panel className="p-4" role="note" aria-label={S.helpTitle} data-testid="first-call-help">
          <h3 className="text-sm font-semibold">{S.helpTitle}</h3>
          <ol className="mt-1 list-decimal pl-5 text-sm text-dim"><li>{S.help1}</li><li>{S.help2}</li></ol>
          <a href="/help" className="mt-2 inline-block text-sm font-semibold text-accent hover:underline">{S.helpLink}</a>
        </Panel>
      )}
    </div>
  );
}
