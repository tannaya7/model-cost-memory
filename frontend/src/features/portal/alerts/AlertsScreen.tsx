import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { apiFetch } from "../../../shared/api/apiFetch";
import { timeAgo } from "../../../ui/format";
import { Panel, Pill } from "../../../ui/primitives";
import { ALERTS, ALERT_KINDS } from "../copy";
import { Explain } from "../shared/Explain";
import { ScreenHeader } from "../shared/ScreenHeader";
import { EmptyPanel, ErrorPanel, LoadingPanel, NotAllowedPanel } from "../shared/StatePanels";
import { usePortal } from "../shell/context";

/** One heads-up as the server sends it (AlertsOut). */
export type PortalAlertRow = { kind: string; group_id: string | null; message: string; at: string; title?: string | null; why?: string | null; group_name?: string | null; severity?: string | null };

const SEVERITY = { bad: ALERTS.needsNow, warn: ALERTS.lookSoon, info: ALERTS.info } as const;
const ORDER = { bad: 0, warn: 1, info: 2 } as const;
export const kindOf = (kind: string) => ALERT_KINDS[kind] ?? { title: ALERTS.unknownTitle, means: ALERTS.unknownMeans, tone: "info" as const };
/** The server says act (do something soon) or look (worth a look); older answers carry only the kind. */
const toneOf = (a: PortalAlertRow): keyof typeof ORDER => (a.severity === "act" ? "bad" : a.severity === "look" ? "warn" : kindOf(a.kind).tone);

/** Screen L2: things that need a look, most urgent first, then newest. Admins and viewers see the company; a manager sees their own part. */
export function AlertsScreen() {
  const { orgId, base, role } = usePortal();
  const allowed = role !== "employee";
  const q = useQuery({ queryKey: ["portal", orgId, "alerts-list"], queryFn: () => apiFetch<{ alerts: PortalAlertRow[] }>(`/v1/organisations/${encodeURIComponent(orgId)}/alerts`), enabled: allowed && Boolean(orgId), retry: false });
  if (!allowed) return <NotAllowedPanel />;
  const rows = [...(q.data?.alerts ?? [])].sort((a, b) => ORDER[toneOf(a)] - ORDER[toneOf(b)] || b.at.localeCompare(a.at));
  return (
    <div className="flex min-w-0 flex-col gap-4" data-screen="alerts">
      <ScreenHeader screen="alerts" />
      {role === "manager" && <p className="text-sm text-dim">{ALERTS.managerNote}</p>}
      {q.isPending && <LoadingPanel shape="list" />}
      {q.isError && <ErrorPanel error={q.error} onRetry={() => void q.refetch()} />}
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
                  </Panel>
                </li>
              );
            })}
          </ul>
        </>
      )}
    </div>
  );
}
