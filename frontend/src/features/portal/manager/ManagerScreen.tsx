import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { Button, ButtonLink, Panel, Pill } from "../../../ui/primitives";
import { count, usd } from "../../../ui/format";
import { MANAGER } from "../copy";
import { ChartWithTable } from "../shared/ChartWithTable";
import { Explain } from "../shared/Explain";
import { HiddenGroup } from "../shared/HiddenGroup";
import { PeriodPicker, usePeriod } from "../shared/PeriodPicker";
import { TrendSpark } from "../shared/TrendSpark";
import { ScreenHeader } from "../shared/ScreenHeader";
import { dayLabel, wholePct } from "../shared/format";
import { EmptyPanel, ErrorPanel, LoadingPanel, NotAllowedPanel } from "../shared/StatePanels";
import { StatTile } from "../shared/StatTile";
import { usePortal } from "../shell/context";
import { DayBars } from "../me/DayBars";
import { copyText } from "../join/clipboard";
import { fetchGroupAnalytics, fetchLayout } from "../tree/api";
import { isShown } from "../tree/types";

/** A short sentence the manager can read, naming the scope: this group and what is inside it, never the company. */
export function ScopeStrip({ group }: { group: string }) {
  return (
    <div className="flex flex-wrap items-center gap-2 rounded-[12px] border border-rule bg-surface-2/60 px-3 py-2" data-testid="scope-strip">
      <strong className="text-sm text-ink">{MANAGER.scopeLine(group)}</strong>
      <Explain id="manager.scope" about={MANAGER.scopeLabel} />
      <span className="min-w-0 text-[13px] text-dim">{MANAGER.scopeNote}</span>
      <Pill tone="neutral" icon={false}>{MANAGER.readOnly}</Pill>
    </div>
  );
}

const tone = (s: string | null): "good" | "warn" | "bad" | "neutral" => (s === "Lasts" ? "good" : s === "At risk" ? "warn" : s === "Used up" ? "bad" : "neutral");

/** Screen I: the manager's own group and the groups inside it. Read only. Never the parent's total. */
export function ManagerScreen() {
  const { orgId, base, role, demo } = usePortal();
  const allowed = role !== "employee";
  const [period, setPeriod] = usePeriod();
  const [shared, setShared] = useState<"idle" | "ok" | "failed">("idle");
  const layout = useQuery({ queryKey: ["portal", orgId, "manager-layout"], queryFn: () => fetchLayout(orgId), enabled: allowed && Boolean(orgId), retry: false });
  const mine = layout.data?.your_group_id ?? (demo ? layout.data?.groups.find((g) => g.parent_id === null)?.group_id ?? null : null);
  const q = useQuery({ queryKey: ["portal", orgId, "manager-group", mine, period], queryFn: () => fetchGroupAnalytics(orgId, mine as string, period), enabled: allowed && Boolean(mine), retry: false });
  if (!allowed) return <NotAllowedPanel />;

  const a = q.data;
  const p = a?.published;
  const figures = p && isShown(p) ? p.figures : null;
  const link = typeof window !== "undefined" ? window.location.href : "";
  const share = async () => setShared((await copyText(link)) ? "ok" : "failed");

  return (
    <div className="flex min-w-0 flex-col gap-5" data-screen="manager">
      <ScreenHeader screen="manager" actions={<PeriodPicker value={period} onChange={setPeriod} />} />
      {layout.isPending && <LoadingPanel shape="tiles" />}
      {layout.isError && <ErrorPanel error={layout.error} onRetry={() => void layout.refetch()} />}
      {layout.data && !mine && <EmptyPanel title={MANAGER.noGroup} why="An owner or admin can give you a group to look after." />}
      {mine && q.isPending && <LoadingPanel shape="page" />}
      {q.isError && <ErrorPanel error={q.error} onRetry={() => void q.refetch()} />}

      {a && p && (
        <>
          <ScopeStrip group={a.name} />
          {!figures ? (
            <Panel className="p-4" data-state="hidden">
              <h2 className="text-[15px] font-semibold text-ink">{MANAGER.smallTitle}</h2>
              <p className="mt-1 text-sm text-dim">{MANAGER.smallWhy}</p>
              <div className="mt-3"><ButtonLink to={`${base}/people`} variant="secondary">{MANAGER.smallLink}</ButtonLink></div>
            </Panel>
          ) : figures.calls === 0 ? (
            <EmptyPanel title={MANAGER.empty.title} why={MANAGER.empty.why} />
          ) : (
            <>
              <div className="grid gap-3 sm:grid-cols-2">
                <StatTile label={MANAGER.spend} hint="manager.spend" value={usd(figures.cost_usd)} includes={MANAGER.spendIncludes} />
                <StatTile label={MANAGER.calls} hint="manager.calls" value={count(figures.calls)} includes={MANAGER.callsIncludes} />
              </div>
              {p.series.length > 0 && (
                <Panel className="p-4">
                  <ChartWithTable
                    title={MANAGER.chartTitle}
                    sentence={MANAGER.chartSentence}
                    summary={MANAGER.chartSummary(a.name, p.series.length)}
                    hint="manager.chart"
                    table={{ columns: [...MANAGER.columns], rows: p.series.map((s) => [dayLabel(s.start), count(s.calls), usd(s.cost_usd)]) }}
                  >
                    <DayBars bars={p.series.map((s) => ({ day: s.start, spend: s.cost_usd, calls: s.calls }))} />
                  </ChartWithTable>
                </Panel>
              )}
            </>
          )}

          <Panel className="p-4" aria-label={MANAGER.childrenTitle(a.name)} data-testid="children">
            <h2 className="flex items-center gap-2 text-[15px] font-semibold text-ink">{MANAGER.childrenTitle(a.name)}<Explain id="manager.children" about={MANAGER.childrenTitle(a.name)} /></h2>
            {a.children.length === 0 && !a.other_small_groups ? (
              <p className="mt-2 text-sm text-dim">{MANAGER.childrenNone}</p>
            ) : (
              <ul className="mt-3 flex flex-col gap-2">
                {a.children.map((c) => (
                  <li key={c.group_id}>
                    {isShown(c.published) ? (
                      <div className="flex flex-wrap items-center justify-between gap-2 rounded-[12px] border border-rule px-3 py-2">
                        <span className="min-w-0 break-words text-sm font-semibold text-ink">{c.name}{c.trend?.spike && <span title={c.trend.note ?? undefined} className="ml-2 rounded-full bg-warn-soft px-2 py-0.5 text-[12px] font-semibold text-warn">Higher than usual</span>}</span>
                        <TrendSpark trend={c.trend} />
                        <span className="tabular text-sm text-ink">{usd(c.published.figures.cost_usd)}</span>
                        <Link className="text-sm font-semibold text-accent hover:underline" to={`${base}/tree?node=${encodeURIComponent(c.group_id)}`}>{MANAGER.open}<span className="sr-only"> {c.name}</span></Link>
                      </div>
                    ) : (
                      <HiddenGroup name={c.name} variant="row" />
                    )}
                  </li>
                ))}
                {a.other_small_groups && isShown(a.other_small_groups) && (
                  <li className="flex flex-wrap items-center justify-between gap-2 rounded-[12px] border border-rule px-3 py-2 text-sm"><span className="font-semibold text-ink">{MANAGER.other}</span><span className="tabular text-ink">{usd(a.other_small_groups.figures.cost_usd)}</span></li>
                )}
              </ul>
            )}
          </Panel>

          <Panel className="p-4" aria-label={MANAGER.modelsTitle}>
            <h2 className="flex items-center gap-2 text-[15px] font-semibold text-ink">{MANAGER.modelsTitle}<Explain id="manager.models" about={MANAGER.modelsTitle} /></h2>
            {a.models.length === 0 || !figures ? (
              <p className="mt-2 text-sm text-dim">{MANAGER.modelsNone}</p>
            ) : (
              <ul className="mt-2 flex flex-col gap-1 text-sm text-ink">{a.models.map((m) => <li key={m.model} className="flex justify-between gap-3"><span className="min-w-0 break-words">{m.model}</span><span className="tabular">{wholePct(m.share_of_calls)}</span></li>)}</ul>
            )}
            <div className="mt-3 flex flex-wrap items-center gap-3 text-sm text-dim">
              <span className="flex items-center gap-2">{MANAGER.limitLabel}: <Pill tone={tone(a.limit_status)} icon={false}>{a.limit_status ?? "Not stated"}</Pill><Explain id="manager.limit" about={MANAGER.limitLabel} /></span>
              <span className="flex items-center gap-2">{MANAGER.planFitLabel}: <Pill tone="neutral" icon={false}>{a.plan_fit ?? "Not enough data yet"}</Pill><Explain id="manager.planFit" about={MANAGER.planFitLabel} /></span>
            </div>
            <p className="mt-2 text-[13px] text-dim">{MANAGER.readOnlyNote}</p>
          </Panel>

          <div className="flex flex-wrap items-center gap-3">
            <ButtonLink to={`${base}/people`} variant="secondary">{MANAGER.inviteLink}</ButtonLink>
            <Explain id="manager.invite" about={MANAGER.inviteLink} />
            <Button onClick={() => void share()}>{MANAGER.share}</Button>
            <Explain id="manager.share" about={MANAGER.share} />
          </div>
          {shared === "ok" && <p role="status" className="text-[13px] text-ok">{MANAGER.shared}</p>}
          {shared === "failed" && (
            <div>
              <p role="alert" className="text-[13px] text-bad">{MANAGER.shareFailed}</p>
              <input readOnly aria-label={MANAGER.share} value={link} onFocus={(e) => e.currentTarget.select()} className="mt-1 w-full rounded-[10px] border border-rule bg-surface px-3 py-2 text-sm text-ink" />
            </div>
          )}
        </>
      )}
    </div>
  );
}
