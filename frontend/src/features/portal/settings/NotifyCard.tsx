import { useState } from "react";
import { ApiError } from "../../../shared/api/apiFetch";
import { cx, Panel, Pill, Skeleton } from "../../../ui/primitives";
import { SETTINGS } from "../copy";
import { Explain } from "../shared/Explain";
import { useDemoGuard } from "../demo/demoGuard";
import { ChatSection } from "./ChatSection";
import { useNotify, useSetNotify, type Digest, type NotifyChange } from "./api";

const DIGESTS: Array<{ value: Digest; label: string }> = [
  { value: "off", label: SETTINGS.digestOff },
  { value: "daily", label: SETTINGS.digestDaily },
  { value: "weekly", label: SETTINGS.digestWeekly },
];

/** Which kinds of heads-up show in the app, and how often to see a summary. Everything is in the app; nothing is emailed. */
export function NotifyCard({ orgId, canEdit }: { orgId: string; canEdit: boolean }) {
  const q = useNotify(orgId);
  const set = useSetNotify(orgId);
  const guard = useDemoGuard();
  const [msg, setMsg] = useState<"idle" | "saved" | "failed">("idle");
  const notReady = q.error instanceof ApiError && q.error.status === 501;
  const editable = canEdit && (q.data?.can_edit ?? true) && !notReady;
  const change = (c: NotifyChange) => {
    if (!q.data || guard()) return;
    setMsg("idle");
    set.mutate(c, { onSuccess: () => setMsg("saved"), onError: () => setMsg("failed") });
  };
  return (
    <Panel className="p-4" aria-label={SETTINGS.notifyTitle} data-testid="notify-card">
      <h2 className="flex items-center gap-2 text-[15px] font-semibold text-ink">{SETTINGS.notifyTitle}<Explain id="settings.notify" about={SETTINGS.notifyTitle} /></h2>
      <p className="mt-1 text-sm text-dim">{SETTINGS.notifyNote}</p>
      <div className="mt-2 flex flex-wrap items-center gap-2">
        <Pill tone="info">{SETTINGS.emailStatus}</Pill>
        <Explain id="settings.emailStatus" about={SETTINGS.emailStatus} />
      </div>
      <p className="mt-1 text-sm text-dim">{q.data?.where || SETTINGS.emailWhy}</p>
      {q.isPending && <Skeleton className="mt-3 h-24 w-full" />}
      {q.isError && !notReady && <p role="alert" className="mt-2 text-sm text-bad">We could not load this. Nothing was lost.</p>}
      {q.data && !editable && <p className="mt-2 text-sm text-dim" data-testid="notify-readonly">{SETTINGS.notifyReadOnly}</p>}
      {q.data && (
        <>
          <ul className="mt-3 flex flex-col gap-2">
            {q.data.kinds.map((k) => (
              <li key={k.kind} className="flex items-center justify-between gap-3 rounded-[12px] border border-rule px-3 py-2">
                <span className="min-w-0">
                  <span id={`n-${k.kind}`} className="block text-sm text-ink">{k.label}</span>
                  <span className="block text-[13px] text-dim">{k.help}</span>
                </span>
                <span className="flex shrink-0 items-center gap-2">
                  <span className="text-sm font-semibold text-ink">{k.on ? "On" : "Off"}</span>
                  <button
                    type="button"
                    role="switch"
                    aria-checked={k.on}
                    aria-labelledby={`n-${k.kind}`}
                    disabled={!editable || set.isPending}
                    onClick={() => change({ kinds: { [k.kind]: !k.on } })}
                    className={cx("relative h-8 w-14 rounded-full border transition-colors disabled:cursor-not-allowed disabled:opacity-50", k.on ? "border-accent bg-accent" : "border-rule-strong bg-surface-3")}
                  >
                    <span className={cx("absolute top-1 h-6 w-6 rounded-full bg-white shadow transition-all", k.on ? "left-7" : "left-1")} />
                  </button>
                </span>
              </li>
            ))}
          </ul>
          <fieldset className="mt-4" data-testid="digest">
            <legend className="flex items-center gap-2 text-sm font-semibold text-ink">{SETTINGS.digestTitle}</legend>
            <p className="mt-1 text-sm text-dim">{SETTINGS.digestNote}</p>
            <div className="mt-2 flex flex-wrap gap-2">
              {DIGESTS.map((d) => (
                <button
                  key={d.value}
                  type="button"
                  aria-pressed={q.data.digest === d.value}
                  disabled={!editable || set.isPending}
                  onClick={() => change({ digest: d.value })}
                  className={cx("rounded-full border px-3 py-1.5 text-sm font-semibold disabled:cursor-not-allowed disabled:opacity-50", q.data.digest === d.value ? "border-accent bg-accent text-white" : "border-rule-strong text-ink")}
                >
                  {d.label}
                </button>
              ))}
            </div>
          </fieldset>
        </>
      )}
      {q.data && editable && <ChatSection orgId={orgId} />}
      {notReady && <p className="mt-2 text-sm text-dim" data-testid="notify-not-ready">{SETTINGS.notifyNotReady}</p>}
      {msg === "saved" && <p role="status" className="mt-2 text-sm text-ok">{SETTINGS.notifySaved}</p>}
      {msg === "failed" && <p role="alert" className="mt-2 text-sm text-bad">{SETTINGS.notifyFailed}</p>}
    </Panel>
  );
}
