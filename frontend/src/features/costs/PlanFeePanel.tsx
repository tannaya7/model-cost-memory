/** "What your plan really cost, by AI task": the monthly plan fee shared across AI tasks by how much each used. An allocation, not a bill. */
import { Link } from "react-router-dom";
import { useP } from "../../app/project";
import { useBillingMode } from "../projects/hooks/useBillingMode";
import { usePlan } from "../plan/usePlan";
import { MISSING_TEXT } from "../plan/notOnPlan";
import { NotOnYourPlan } from "../../ui/NotOnYourPlan";
import { count, pct } from "../../ui/format";
import { EmptyState, ErrorState, Panel, PanelHeader, Skeleton } from "../../ui/primitives";
import { usePlanFee } from "./planFeeApi";

/** Always two decimals: these amounts add up to the fee, so cents are not rounded away. */
const usd = (v: number | null | undefined) => (v == null ? "–" : `$${v.toLocaleString("en", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`);

export function PlanFeeBody({ days }: { days: number }) {
  const p = useP();
  const q = usePlanFee(days);
  if (q.isPending) return <Skeleton className="h-40" />;
  if (q.isError) return <ErrorState error={q.error} onRetry={() => void q.refetch()} />;
  const d = q.data;
  if (!d.available) {
    const noFee = d.plan_fee_usd_month === null && d.pay_mode !== "per_use";
    return (
      <div data-testid="plan-fee-unavailable">
        <EmptyState title={d.reason ?? "This view is not available yet."} hint={noFee ? undefined : "Nothing is estimated until there is something to share."} />
        {noFee && <p className="mt-2 text-sm"><Link className="text-ink underline" to={`${p("/settings")}#billing`}>Enter what you pay for your plan</Link></p>}
      </div>
    );
  }
  return (
    <div className="flex flex-col gap-3" data-testid="plan-fee">
      <p className="text-sm text-dim" data-testid="plan-fee-period">Period: last {d.period_days} days · plan fee {usd(d.plan_fee_usd_month)} a month</p>
      <div className="overflow-x-auto" role="group" aria-label="Plan fee by AI task" tabIndex={0}>
        <table className="w-full min-w-[28rem] text-left text-sm">
          <caption className="sr-only">Your plan fee shared across AI tasks by usage, over the last {d.period_days} days</caption>
          <thead>
            <tr className="text-xs text-muted">
              <th scope="col" className="py-1 font-medium">AI task</th>
              <th scope="col" className="text-right font-medium">Calls</th>
              <th scope="col" className="text-right font-medium">Share of use</th>
              <th scope="col" className="text-right font-medium">Your plan fee share</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-rule">
            {d.items.map((r) => (
              <tr key={r.job} data-testid="plan-fee-row">
                <th scope="row" className="py-2 text-left font-medium text-ink [overflow-wrap:anywhere]">{r.job}</th>
                <td className="tabular text-right">{count(r.runs)}</td>
                <td className="tabular text-right">{pct(r.share, 0)}</td>
                <td className="tabular text-right">{usd(r.allocated_usd)}</td>
              </tr>
            ))}
          </tbody>
          <tfoot>
            <tr className="border-t border-rule font-semibold" data-testid="plan-fee-total">
              <th scope="row" className="py-2 text-left">Total for this period</th>
              <td />
              <td />
              <td className="tabular text-right">{usd(d.fee_for_period_usd)}</td>
            </tr>
          </tfoot>
        </table>
      </div>
      {d.unpriced_runs > 0 && <p className="text-xs text-muted" data-testid="plan-fee-unpriced">{count(d.unpriced_runs)} {d.unpriced_runs === 1 ? "call" : "calls"} could not be priced and {d.unpriced_runs === 1 ? "is" : "are"} left out.</p>}
      <p className="text-xs text-muted" data-testid="plan-fee-note">{d.note}</p>
    </div>
  );
}

/** The whole panel; hidden unless the project pays by subscription or both. */
export function PlanFeePanel({ days }: { days: number }) {
  const { mode } = useBillingMode();
  const { has } = usePlan();
  if (mode === "per_use") return null;
  if (!has("plan_fee")) {
    return (
      <Panel className="p-5 md:p-6" id="plan-fee">
        <PanelHeader title="What your plan really cost, by AI task" hint="Your monthly plan fee shared across your AI tasks by how much each used." />
        <div className="mt-4"><NotOnYourPlan what="Real dollar cost is not on your plan" why="Your project is on the Free plan. Token use and list price are shown everywhere else." missing={[MISSING_TEXT.plan_fee]} /></div>
      </Panel>
    );
  }
  return (
    <Panel className="p-5 md:p-6" id="plan-fee">
      <PanelHeader title="What your plan really cost, by AI task" hint="Your monthly plan fee shared across your AI tasks by how much each used. A share worked out from usage, not a bill." />
      <div className="mt-4"><PlanFeeBody days={days} /></div>
    </Panel>
  );
}
