import { Button } from "../../../ui/primitives";
import { usd } from "../../../ui/format";
import { WIZARD } from "../copy";
import { Explain } from "../shared/Explain";
import type { CatalogPlan } from "./api";
import type { PlanDraft } from "./draft";
import { ordered, type GroupDraft } from "./tree";

const S = WIZARD.s3;
export const NO_PLAN: PlanDraft = { plan: "", otherName: "", seats: "", price: "" };

export const isSeats = (s: string) => s.trim() === "" || /^\d+$/.test(s.trim());
export const isPrice = (s: string) => s.trim() === "" || (/^\d+(\.\d+)?$/.test(s.trim()) && Number.isFinite(Number(s)));
const num = (s: string) => (s.trim() === "" ? 0 : Number(s));

/** What the typed rows add up to each month: seats times price. Only what was typed. */
export function monthlyTotal(rows: PlanDraft[]): number {
  return rows.reduce((sum, r) => (r.plan === "" || r.plan === "api" ? sum : sum + num(r.seats) * num(r.price)), 0);
}

/** A3: which plan each group uses, how many seats, and what each seat costs. A price we have not checked must be typed. */
export function Step3Plans({ groups, plans, catalog, catalogFailed, error, onChange }: {
  groups: GroupDraft[]; plans: Record<string, PlanDraft>; catalog: CatalogPlan[]; catalogFailed: boolean; error: string | null;
  onChange: (plans: Record<string, PlanDraft>) => void;
}) {
  const rows = ordered(groups);
  const get = (ref: string) => plans[ref] ?? NO_PLAN;
  const set = (ref: string, patch: Partial<PlanDraft>) => onChange({ ...plans, [ref]: { ...get(ref), ...patch } });
  const pick = (ref: string, plan: string) => {
    const found = catalog.find((c) => c.plan_id === plan);
    set(ref, { plan, price: found?.fee_usd_month != null ? String(found.fee_usd_month) : plan === "api" ? "" : get(ref).price });
  };
  const fillAll = (plan: string) => {
    const found = catalog.find((c) => c.plan_id === plan);
    const next: Record<string, PlanDraft> = {};
    for (const r of rows) next[r.ref] = { ...get(r.ref), plan, price: found?.fee_usd_month != null ? String(found.fee_usd_month) : get(r.ref).price };
    onChange(next);
  };
  const total = monthlyTotal(rows.map((r) => get(r.ref)));
  const planSelect = (value: string, label: string, onPick: (v: string) => void) => (
    <select aria-label={label} value={value} onChange={(e) => onPick(e.target.value)} className="min-w-0 rounded-[10px] border border-rule bg-surface px-2 py-1.5 text-sm">
      <option value="">{S.pick}</option>
      {catalog.map((c) => <option key={c.plan_id} value={c.plan_id}>{c.provider} {c.name}</option>)}
      <option value="api">{S.payPerUse}</option>
      <option value="other">{S.other}</option>
    </select>
  );
  if (rows.length === 0) return <p className="text-sm text-dim">{S.none}</p>;
  return (
    <div className="flex min-w-0 flex-col gap-4">
      {catalogFailed && <p role="note" className="text-sm text-dim">{S.catalogError}</p>}
      <div className="hidden grid-cols-[minmax(0,1.2fr)_minmax(0,1.6fr)_5rem_7rem] gap-2 px-2 text-xs font-semibold text-dim md:grid">
        <span>{S.group}</span><span>{S.plan}</span>
        <span className="flex items-center gap-1">{S.seats}<Explain id="wizard.seats" about={S.seats} /></span>
        <span className="flex items-center gap-1">{S.price}<Explain id="wizard.price" about={S.price} /></span>
      </div>
      <ul className="flex flex-col gap-2">
        {rows.map((r) => {
          const p = get(r.ref);
          const found = catalog.find((c) => c.plan_id === p.plan);
          const typed = p.plan === "other" || (found && found.fee_usd_month == null);
          const api = p.plan === "api";
          return (
            <li key={r.ref} data-plan-row={r.name} className="grid min-w-0 grid-cols-1 items-start gap-2 rounded-[10px] border border-rule px-2 py-2 text-sm md:grid-cols-[minmax(0,1.2fr)_minmax(0,1.6fr)_5rem_7rem]">
              <span className="min-w-0 break-words font-medium">{r.name}</span>
              <span className="flex min-w-0 flex-col gap-1">
                {planSelect(p.plan, `${S.plan}: ${r.name}`, (v) => pick(r.ref, v))}
                {p.plan === "other" && <input aria-label={`${S.otherName}: ${r.name}`} placeholder={S.otherName} value={p.otherName} onChange={(e) => set(r.ref, { otherName: e.target.value })} className="rounded-[10px] border border-rule bg-surface px-2 py-1.5 text-sm" />}
              </span>
              <input aria-label={`${S.seats}: ${r.name}`} inputMode="numeric" disabled={p.plan === ""} value={p.seats} onChange={(e) => set(r.ref, { seats: e.target.value })} aria-invalid={!isSeats(p.seats)} className="min-w-0 rounded-[10px] border border-rule bg-surface px-2 py-1.5 text-sm" />
              <span className="min-w-0">
                {api ? <span className="text-dim">{S.noPrice}</span> : (
                  <input aria-label={`${S.price}: ${r.name}`} inputMode="decimal" disabled={p.plan === ""} value={p.price} onChange={(e) => set(r.ref, { price: e.target.value })} aria-invalid={!isPrice(p.price)} className="w-full min-w-0 rounded-[10px] border border-rule bg-surface px-2 py-1.5 text-sm" />
                )}
                {typed && <span className="mt-1 block text-xs text-warn">{S.notChecked}</span>}
                {!isSeats(p.seats) && <span role="alert" className="mt-1 block text-xs text-bad">{S.seatsError}</span>}
                {!isPrice(p.price) && <span role="alert" className="mt-1 block text-xs text-bad">{S.priceError}</span>}
              </span>
            </li>
          );
        })}
      </ul>
      <div className="flex flex-wrap items-center gap-2">
        {planSelect("", S.fillWith, (v) => v && fillAll(v))}
        <span className="text-sm font-semibold">{S.fillAll}</span>
        <Explain id="wizard.fillAll" about={S.fillAll} />
        <Button variant="ghost" size="sm" onClick={() => onChange({})}>{S.unknown}</Button>
      </div>
      <p className="flex items-center gap-2 text-base font-semibold" data-testid="monthly-total">{S.monthly(usd(total))}<Explain id="wizard.monthly" about={S.monthly("")} /></p>
      {error && <p role="alert" className="text-sm text-bad">{error}</p>}
      <p className="text-sm text-dim">{S.skipNote}</p>
    </div>
  );
}
