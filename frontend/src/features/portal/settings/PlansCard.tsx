import { useState } from "react";
import { Button, Panel, Pill, Skeleton } from "../../../ui/primitives";
import { usd } from "../../../ui/format";
import type { PlanRow } from "../advisor/types";
import { SETTINGS } from "../copy";
import { Explain } from "../shared/Explain";
import { dayLabel } from "../shared/format";
import { EmptyPanel, ErrorPanel } from "../shared/StatePanels";
import { useDemoGuard } from "../demo/demoGuard";
import { usePlans, useSetPrice } from "./api";

function Row({ plan, canEdit }: { plan: PlanRow; canEdit: boolean }) {
  const [text, setText] = useState("");
  const [msg, setMsg] = useState<"idle" | "bad" | "saved" | "failed">("idle");
  const set = useSetPrice();
  const guard = useDemoGuard();
  const save = () => {
    if (guard()) return;
    const n = Number(text);
    if (text.trim() === "" || !Number.isFinite(n) || n < 0) return setMsg("bad");
    set.mutate({ plan, price: n }, { onSuccess: () => setMsg("saved"), onError: () => setMsg("failed") });
  };
  const unchecked = plan.fee_usd_month === null;
  return (
    <li className="rounded-[12px] border border-rule p-3" data-plan={plan.name}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="min-w-0">
          <h3 className="break-words text-sm font-semibold text-ink">{plan.name}</h3>
          <p className="text-[13px] text-dim">{plan.provider}</p>
        </div>
        <div className="flex flex-wrap items-center gap-2 text-sm text-ink">
          {unchecked ? <Pill tone="warn">{SETTINGS.notChecked}</Pill> : <span className="tabular font-semibold">{usd(plan.fee_usd_month)} {SETTINGS.perMonth}</span>}
          {!plan.is_default && !unchecked && <Pill tone="info">{SETTINGS.typedPill}</Pill>}
          <Explain id="settings.priceTyped" about={SETTINGS.priceLabel(plan.name)} />
        </div>
      </div>
      <p className="mt-1 text-[13px] text-dim">{plan.as_of ? SETTINGS.asOf(dayLabel(plan.as_of)) : plan.fee_note ?? SETTINGS.notChecked}{plan.source_label ? `. ${plan.source_label}` : ""}</p>
      {unchecked && canEdit && (
        <div className="mt-2 flex flex-wrap items-end gap-2">
          <label className="min-w-0 text-[13px] font-semibold text-dim">
            {SETTINGS.typePrice}
            <input inputMode="decimal" aria-label={SETTINGS.priceLabel(plan.name)} value={text} onChange={(e) => { setText(e.target.value); setMsg("idle"); }} className="mt-1 block w-full min-w-0 rounded-[10px] border border-rule bg-surface px-3 py-2 text-sm text-ink" />
          </label>
          <Button variant="primary" disabled={set.isPending} onClick={save}>{SETTINGS.savePrice}</Button>
        </div>
      )}
      {msg === "bad" && <p role="alert" className="mt-1 text-[13px] text-bad">{SETTINGS.priceBad}</p>}
      {msg === "failed" && <p role="alert" className="mt-1 text-[13px] text-bad">{SETTINGS.priceFailed}</p>}
      {msg === "saved" && <p role="status" className="mt-1 text-[13px] text-ok">{SETTINGS.priceSaved}</p>}
    </li>
  );
}

/** Plans and what they cost. A price we have not checked gets a box to type it. */
export function PlansCard({ canEdit }: { canEdit: boolean }) {
  const q = usePlans();
  return (
    <Panel className="p-4" aria-label={SETTINGS.plansTitle} data-testid="plans-card">
      <h2 className="flex items-center gap-2 text-[15px] font-semibold text-ink">{SETTINGS.plansTitle}<Explain id="settings.plans" about={SETTINGS.plansTitle} /></h2>
      <p className="mt-1 text-sm text-dim">{SETTINGS.plansNote}</p>
      {q.isPending && <Skeleton className="mt-3 h-24 w-full" />}
      {q.isError && <div className="mt-3"><ErrorPanel error={q.error} onRetry={() => void q.refetch()} /></div>}
      {q.data && q.data.plans.length === 0 && <div className="mt-3"><EmptyPanel title={SETTINGS.plansEmpty.title} why={SETTINGS.plansEmpty.why} /></div>}
      {q.data && q.data.plans.length > 0 && <ul className="mt-3 grid gap-3 md:grid-cols-2">{q.data.plans.map((p) => <Row key={p.plan_id} plan={p} canEdit={canEdit} />)}</ul>}
    </Panel>
  );
}
