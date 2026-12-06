import { useMemo, useState } from "react";
import { Button, Panel } from "../../../ui/primitives";
import { InlineConfirm } from "../../../ui/InlineConfirm";
import { ADVISOR, PERIOD_WORDS } from "../copy";
import { Explain } from "../shared/Explain";
import { PeriodPicker, usePeriod } from "../shared/PeriodPicker";
import { ScreenHeader } from "../shared/ScreenHeader";
import { EmptyPanel, ErrorPanel, LoadingPanel, NotAllowedPanel } from "../shared/StatePanels";
import { dayLabel } from "../shared/format";
import { useDemoGuard } from "../demo/demoGuard";
import { usePortal } from "../shell/context";
import { AccountsEditor } from "./AccountsEditor";
import { CompanySummary } from "./AdviceDepth";
import { AdvisorHeader, AdvisorRowView } from "./AdvisorTable";
import { money, plansByGroup, rollUp } from "./derive";
import { useAccounts, useAdvisor, useAdvisorWrites, useCatalog, useWhatIf } from "./hooks";
import { ReadingsForm } from "./ReadingsForm";
import { Scenarios } from "./Scenarios";
import { Summary } from "./Summary";
import type { ScenarioOut, WhatIfChoice } from "./types";

/** Screen E: which plan each group needs, what you would save, and a calculator to try plans by hand. */
export function AdvisorScreen() {
  const { orgId, role } = usePortal();
  const allowed = role === "owner" || role === "admin" || role === "viewer" || role === "manager";
  const isManager = role === "manager"; // reads the advice and accounts of their own part, and can try plans; saves and writes are for admins
  const canEdit = role === "owner" || role === "admin";
  const [period, setPeriod] = usePeriod();
  const advice = useAdvisor(orgId, period, allowed);
  const accounts = useAccounts(orgId, allowed);
  const catalog = useCatalog(allowed);
  const writes = useAdvisorWrites(orgId);
  const guard = useDemoGuard();
  const [tries, setTries] = useState<Record<string, string>>({});
  const [confirming, setConfirming] = useState(false);
  const [applyError, setApplyError] = useState<string | null>(null);
  const [done, setDone] = useState<string | null>(null);

  const plans = catalog.data?.plans ?? [];
  const current = useMemo(() => plansByGroup(accounts.data ?? [], plans), [accounts.data, plans]);
  const rows = advice.data?.rows ?? [];
  const roll = useMemo(() => rollUp(rows), [rows]);

  const changed: WhatIfChoice[] = Object.entries(tries)
    .filter(([g, p]) => p && p !== current.get(g)?.planId)
    .map(([group_id, plan_id]) => ({ group_id, plan_id }));
  /** Only groups that show a cost count toward the live total, and only plans whose price we know. */
  const counted = changed.filter((c) => {
    const r = rows.find((x) => x.group_id === c.group_id);
    const plan = plans.find((p) => p.plan_id === c.plan_id);
    return r?.status === "shown" && r.cost_now_usd !== null && (plan?.fee_usd_month != null || current.get(c.group_id)?.typed);
  });
  const total = useWhatIf(orgId, counted);
  const live = counted.length > 0 && total.data && total.data.cost_now_usd !== null ? total.data : null;

  if (!allowed) return <NotAllowedPanel />;

  const checked = plans.map((p) => p.as_of).filter(Boolean).sort().pop();
  const less = roll.base >= 0;
  const headline = !roll.hasAny || Math.round(roll.base) === 0
    ? ADVISOR.headlineNone
    : less ? ADVISOR.headline(money(roll.base), money(roll.low), money(roll.high)) : ADVISOR.headlineMore(money(-roll.base), money(-roll.high), money(-roll.low));
  const groups = rows.map((r) => ({ id: r.group_id, name: r.group_name }));

  const apply = async () => {
    if (guard()) return;
    setApplyError(null);
    try {
      const made = await writes.saveScenario.mutateAsync({ name: `Applied on ${dayLabel(new Date().toISOString())}`, choices: changed });
      const out = await writes.apply.mutateAsync(made.scenario_id);
      setTries({});
      setConfirming(false);
      setDone(ADVISOR.applied(out.applied_to));
    } catch {
      setApplyError(ADVISOR.applyFail);
    }
  };
  const load = (s: ScenarioOut) => {
    setDone(null);
    setTries(Object.fromEntries(s.choices.map((c) => [c.group_id, c.plan_id])));
  };

  return (
    <div className="flex min-w-0 flex-col gap-5" data-screen="advisor">
      <ScreenHeader screen="advisor" actions={<PeriodPicker value={period} onChange={setPeriod} />} />

      {advice.isPending && <LoadingPanel />}
      {advice.isError && <ErrorPanel error={advice.error} onRetry={() => void advice.refetch()} />}

      {advice.data && (
        <>
          <p className="flex flex-wrap items-center gap-2 text-sm text-dim">
            <span>{ADVISOR.intro} {ADVISOR.basedOn(PERIOD_WORDS[period])}</span>
          </p>
          {!canEdit && <p role="note" className="rounded-[12px] border border-rule bg-surface-2 px-4 py-2 text-sm text-dim">{ADVISOR.readOnly}</p>}
          {done && <p role="status" className="rounded-[12px] border border-ok/40 bg-ok-soft px-4 py-2 text-sm text-ink" data-testid="applied">{done}</p>}

          {rows.length === 0 ? (
            <EmptyPanel title={ADVISOR.empty.title} why={ADVISOR.empty.why} />
          ) : (
            <>
              {advice.data.summary && <CompanySummary summary={advice.data.summary} />}
              <Summary
                n={{ today: roll.today, ifSwitch: live ? roll.today - (live.cost_now_usd ?? 0) + (live.cost_then_usd ?? 0) : roll.advised, source: live ? "tries" : "advice", working: counted.length > 0 && total.isFetching }}
                headline={headline}
                low={live ? live.saving_low_usd : roll.hasAny ? roll.low : null}
                high={live ? live.saving_high_usd : roll.hasAny ? roll.high : null}
                unseen={advice.data.depends_on_unseen_use_usd}
              />

              <Panel className="p-4" aria-label={ADVISOR.tableCaption}>
                <AdvisorHeader />
                <ul className="flex flex-col" data-testid="advisor-rows">
                  {rows.map((r) => (
                    <AdvisorRowView
                      key={r.group_id}
                      orgId={orgId}
                      row={r}
                      current={current.get(r.group_id)}
                      plans={plans}
                      tryPlanId={tries[r.group_id] ?? null}
                      onTry={(p) => { setDone(null); setTries((t) => { const n = { ...t }; if (p) n[r.group_id] = p; else delete n[r.group_id]; return n; }); }}
                      accountsHref="#accounts"
                    />
                  ))}
                </ul>
                <div className="mt-4 flex flex-wrap items-center gap-3 border-t border-rule pt-4">
                  <span className="flex items-center gap-1.5">
                    <Button onClick={() => { setTries({}); setConfirming(false); }} disabled={changed.length === 0}>{ADVISOR.reset}</Button>
                    <Explain id="advisor.reset" about={ADVISOR.reset} />
                  </span>
                  {canEdit && (
                    <span className="flex items-center gap-1.5">
                      <Button variant="primary" onClick={() => setConfirming(true)} disabled={changed.length === 0 || confirming}>{ADVISOR.apply}</Button>
                      <Explain id="advisor.apply" about={ADVISOR.apply} />
                    </span>
                  )}
                  {canEdit && <p className="min-w-0 flex-1 text-[13px] text-dim">{ADVISOR.applyNote}</p>}
                </div>
                {confirming && (
                  <InlineConfirm
                    label={ADVISOR.applyConfirmTitle}
                    confirmLabel={ADVISOR.applyYes}
                    cancelLabel={ADVISOR.applyNo}
                    busy={writes.apply.isPending || writes.saveScenario.isPending}
                    busyLabel={ADVISOR.applying}
                    error={applyError}
                    onConfirm={() => void apply()}
                    onCancel={() => { setConfirming(false); setApplyError(null); }}
                  >
                    <p className="font-semibold text-ink">{ADVISOR.applyConfirmTitle}</p>
                    <p className="mt-1">{ADVISOR.applyConfirm}</p>
                  </InlineConfirm>
                )}
                <p className="mt-3 text-[12px] text-muted">
                  {ADVISOR.estimateLine}{checked ? ` ${ADVISOR.pricesChecked(dayLabel(checked))}` : ""}
                </p>
              </Panel>

              {!isManager && <Scenarios orgId={orgId} choices={changed} canEdit={canEdit} onLoad={load} />}
            </>
          )}

          {accounts.data && <AccountsEditor orgId={orgId} accounts={accounts.data} plans={plans} groups={groups} canEdit={canEdit} />}
          {canEdit && rows.length > 0 && <ReadingsForm orgId={orgId} groups={rows.filter((r) => r.status === "shown").map((r) => ({ id: r.group_id, name: r.group_name }))} />}
        </>
      )}
    </div>
  );
}
