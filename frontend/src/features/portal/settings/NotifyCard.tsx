import { useState } from "react";
import { ApiError } from "../../../shared/api/apiFetch";
import { cx, Panel, Pill, Skeleton } from "../../../ui/primitives";
import { SETTINGS } from "../copy";
import { Explain } from "../shared/Explain";
import { useDemoGuard } from "../demo/demoGuard";
import { useNotify, useSetNotify, type NotifyAnswer } from "./api";

const ROWS: Array<{ key: keyof NotifyAnswer; label: string }> = [
  { key: "email_alerts", label: SETTINGS.emailAlerts },
  { key: "weekly_summary", label: SETTINGS.weeklySummary },
  { key: "limit_warnings", label: SETTINGS.limitWarnings },
];

/** What we would send and where. Email is shown as "not set up yet", with the plain reason. */
export function NotifyCard({ orgId, canEdit }: { orgId: string; canEdit: boolean }) {
  const q = useNotify(orgId);
  const set = useSetNotify(orgId);
  const guard = useDemoGuard();
  const [msg, setMsg] = useState<"idle" | "saved" | "failed">("idle");
  const notReady = q.error instanceof ApiError && q.error.status === 501;
  const flip = (k: keyof NotifyAnswer) => {
    if (!q.data || guard()) return;
    setMsg("idle");
    set.mutate({ [k]: !q.data[k] }, { onSuccess: () => setMsg("saved"), onError: () => setMsg("failed") });
  };
  return (
    <Panel className="p-4" aria-label={SETTINGS.notifyTitle} data-testid="notify-card">
      <h2 className="flex items-center gap-2 text-[15px] font-semibold text-ink">{SETTINGS.notifyTitle}<Explain id="settings.notify" about={SETTINGS.notifyTitle} /></h2>
      <p className="mt-1 text-sm text-dim">{SETTINGS.notifyNote}</p>
      <div className="mt-2 flex flex-wrap items-center gap-2">
        <Pill tone="warn">{SETTINGS.emailStatus}</Pill>
        <Explain id="settings.emailStatus" about={SETTINGS.emailStatus} />
      </div>
      <p className="mt-1 text-sm text-dim">{SETTINGS.emailWhy}</p>
      {q.isPending && <Skeleton className="mt-3 h-24 w-full" />}
      {q.isError && !notReady && <p role="alert" className="mt-2 text-sm text-bad">We could not load this. Nothing was lost.</p>}
      {(q.data || notReady) && (
        <ul className="mt-3 flex flex-col gap-2">
          {ROWS.map((r) => (
            <li key={r.key} className="flex items-center justify-between gap-3 rounded-[12px] border border-rule px-3 py-2">
              <span id={`n-${r.key}`} className="min-w-0 text-sm text-ink">{r.label}</span>
              <span className="flex shrink-0 items-center gap-2">
                <span className="text-sm font-semibold text-ink">{q.data?.[r.key] ? "On" : "Off"}</span>
                <button
                  type="button"
                  role="switch"
                  aria-checked={Boolean(q.data?.[r.key])}
                  aria-labelledby={`n-${r.key}`}
                  disabled={!canEdit || notReady || set.isPending}
                  onClick={() => flip(r.key)}
                  className={cx("relative h-8 w-14 rounded-full border transition-colors disabled:cursor-not-allowed disabled:opacity-50", q.data?.[r.key] ? "border-accent bg-accent" : "border-rule-strong bg-surface-3")}
                >
                  <span className={cx("absolute top-1 h-6 w-6 rounded-full bg-white shadow transition-all", q.data?.[r.key] ? "left-7" : "left-1")} />
                </button>
              </span>
            </li>
          ))}
        </ul>
      )}
      {notReady && <p className="mt-2 text-sm text-dim" data-testid="notify-not-ready">{SETTINGS.notifyNotReady}</p>}
      {msg === "saved" && <p role="status" className="mt-2 text-sm text-ok">{SETTINGS.notifySaved}</p>}
      {msg === "failed" && <p role="alert" className="mt-2 text-sm text-bad">{SETTINGS.notifyFailed}</p>}
    </Panel>
  );
}
