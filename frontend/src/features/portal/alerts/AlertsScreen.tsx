import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";
import { apiFetch } from "../../../shared/api/apiFetch";
import { shortDate, timeAgo } from "../../../ui/format";
import { Panel, Pill } from "../../../ui/primitives";
import { useDemoGuard } from "../demo/demoGuard";
import { ALERTS, ALERT_KINDS } from "../copy";
import { Explain } from "../shared/Explain";
import { ScreenHeader } from "../shared/ScreenHeader";
import { EmptyPanel, ErrorPanel, LoadingPanel, NotAllowedPanel } from "../shared/StatePanels";
import { usePortal } from "../shell/context";

/** One heads-up as the server sends it (AlertsOut). */
export type PortalAlertRow = { kind: string; group_id: string | null; message: string; at: string; title?: string | null; why?: string | null; group_name?: string | null; severity?: string | null };

type Asleep = { kind: string; kind_label: string; group_id: string | null; group_name: string | null; until: string };
type Muted = { kind: string; kind_label: string };
type AlertsAnswer = { alerts: PortalAlertRow[]; open_count?: number; snoozed?: Asleep[]; muted_kinds?: Muted[]; can_manage?: boolean };
type Control = { path: "snooze" | "mute" | "unmute"; body: Record<string, unknown> };

const SEVERITY = { bad: ALERTS.needsNow, warn: ALERTS.lookSoon, info: ALERTS.info } as const;
const ORDER = { bad: 0, warn: 1, info: 2 } as const;
export const kindOf = (kind: string) => ALERT_KINDS[kind] ?? { title: ALERTS.unknownTitle, means: ALERTS.unknownMeans, tone: "info" as const };
/** The server says act (do something soon) or look (worth a look); older answers carry only the kind. */
const toneOf = (a: PortalAlertRow): keyof typeof ORDER => (a.severity === "act" ? "bad" : a.severity === "look" ? "warn" : kindOf(a.kind).tone);

/** Screen L2: things that need a look, most urgent first, then newest. Admins and viewers see the company; a manager sees their own part. */
export function AlertsScreen() {
  const { orgId, base, role } = usePortal();
  const allowed = role !== "employee";
  const qc = useQueryClient();
  const guard = useDemoGuard();
  const [note, setNote] = useState<"idle" | "done" | "failed">("idle");
  const q = useQuery({ queryKey: ["portal", orgId, "alerts-list"], queryFn: () => apiFetch<AlertsAnswer>(`/v1/organisations/${encodeURIComponent(orgId)}/alerts`), enabled: allowed && Boolean(orgId), retry: false });
  const control = useMutation({
    mutationFn: (c: Control) => apiFetch(`/v1/organisations/${encodeURIComponent(orgId)}/alerts/${c.path}`, { method: "POST", body: JSON.stringify(c.body) }),
    onSuccess: () => { setNote("done"); void qc.invalidateQueries({ queryKey: ["portal", orgId] }); },
    onError: () => setNote("failed"),
  });
  const run = (c: Control) => { if (guard()) return; setNote("idle"); control.mutate(c); };
  const manage = q.data?.can_manage === true;
  const asleep = q.data?.snoozed ?? [];
  const mutedKinds = q.data?.muted_kinds ?? [];
  if (!allowed) return <NotAllowedPanel />;
  const rows = [...(q.data?.alerts ?? [])].sort((a, b) => ORDER[toneOf(a)] - ORDER[toneOf(b)] || b.at.localeCompare(a.at));
  return (
    <div className="flex min-w-0 flex-col gap-4" data-screen="alerts">
      <ScreenHeader screen="alerts" />
      {role === "manager" && <p className="text-sm text-dim">{ALERTS.managerNote}</p>}
      {q.isPending && <LoadingPanel shape="list" />}
      {q.isError && <ErrorPanel error={q.error} onRetry={() => void q.refetch()} />}
      {note === "done" && <p role="status" className="text-sm text-ok">{ALERTS.controlDone}</p>}
      {note === "failed" && <p role="alert" className="text-sm text-bad">{ALERTS.controlFailed}</p>}
      {q.data && rows.length === 0 && <EmptyPanel title={ALERTS.allQuiet.title} why={ALERTS.allQuiet.why} />}
      {rows.length > 0 && (
        <>
          <p className="flex items-center gap-2 text-sm font-semibold text-ink">{ALERTS.count(rows.length)}<Explain id="alerts.list" about={ALERTS.count(rows.length)} /></p>
          <ul className="flex flex-col gap-3" data-testid="alert-list">
            {rows.map((a, i) => {
              const k = kindOf(a.kind);
              const tone = toneOf(a);
              return (
                <li key={`${a.kind}-${a.at}-${i}`}>
                  <Panel className="p-4" data-alert={a.kind}>
                    <div className="flex flex-wrap items-center gap-2">
                      <Pill tone={tone === "info" ? "info" : tone}>{SEVERITY[tone]}</Pill>
                      <Explain id="alerts.severity" about={SEVERITY[tone]} />
                      <h2 className="min-w-0 break-words text-[15px] font-semibold text-ink">{a.title || k.title}</h2>
                    </div>
                    <p className="mt-1 text-sm text-ink">{a.why || a.message}</p>
                    <p className="mt-1 text-[13px] text-dim">{k.means} {ALERTS.when(timeAgo(a.at))}</p>
                    {a.group_id && (
                      <p className="mt-2 flex items-center gap-2">
                        <Link className="text-sm font-semibold text-accent hover:underline" to={`${base}/tree?node=${encodeURIComponent(a.group_id)}`}>{ALERTS.open}</Link>
                        <Explain id="alerts.open" about={ALERTS.open} />
                      </p>
                    )}
                    {manage && (
                      <p className="mt-3 flex flex-wrap items-center gap-2">
                        <button type="button" className="rounded-full border border-rule-strong px-3 py-1 text-[13px] font-semibold text-ink" disabled={control.isPending} onClick={() => run({ path: "snooze", body: { kind: a.kind, group_id: a.group_id, days: 1 } })}>{ALERTS.snoozeDay}</button>
                        <button type="button" className="rounded-full border border-rule-strong px-3 py-1 text-[13px] font-semibold text-ink" disabled={control.isPending} onClick={() => run({ path: "snooze", body: { kind: a.kind, group_id: a.group_id, days: 7 } })}>{ALERTS.snoozeWeek}</button>
                        <button type="button" className="rounded-full border border-rule-strong px-3 py-1 text-[13px] font-semibold text-ink" disabled={control.isPending} onClick={() => run({ path: "mute", body: { kind: a.kind } })}>{ALERTS.muteKind}</button>
                        <Explain id="alerts.snooze" about={ALERTS.snoozeDay} />
                      </p>
                    )}
                  </Panel>
                </li>
              );
            })}
          </ul>
        </>
      )}
      {asleep.length > 0 && (
        <Panel className="p-4" data-testid="asleep-list">
          <h2 className="text-[15px] font-semibold text-ink">{ALERTS.asleepTitle}</h2>
          <ul className="mt-2 flex flex-col gap-2">
            {asleep.map((s) => (
              <li key={`${s.kind}-${s.group_id}`} className="flex flex-wrap items-center justify-between gap-2 text-sm text-ink">
                <span>{s.kind_label}{s.group_name ? ` in ${s.group_name}` : ""}. {ALERTS.asleepBack(shortDate(s.until))}</span>
                {manage && <button type="button" className="text-sm font-semibold text-accent hover:underline" onClick={() => run({ path: "unmute", body: { kind: s.kind, group_id: s.group_id } })}>{ALERTS.wake}</button>}
              </li>
            ))}
          </ul>
        </Panel>
      )}
      {mutedKinds.length > 0 && (
        <Panel className="p-4" data-testid="muted-list">
          <h2 className="text-[15px] font-semibold text-ink">{ALERTS.mutedTitle}</h2>
          <ul className="mt-2 flex flex-col gap-2">
            {mutedKinds.map((m) => (
              <li key={m.kind} className="flex flex-wrap items-center justify-between gap-2 text-sm text-ink">
                <span>{m.kind_label}</span>
                {manage && <button type="button" className="text-sm font-semibold text-accent hover:underline" onClick={() => run({ path: "unmute", body: { kind: m.kind } })}>{ALERTS.unmute}</button>}
              </li>
            ))}
          </ul>
        </Panel>
      )}
    </div>
  );
}
