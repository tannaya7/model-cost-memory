import { useState, type ReactNode } from "react";
import { Button, Panel, PanelHeader } from "../../../ui/primitives";
import { ADVISOR } from "../copy";
import { Explain } from "../shared/Explain";
import { useDemoGuard } from "../demo/demoGuard";
import { dayLabel } from "../shared/format";
import { money } from "./derive";
import { useAdvisorWrites } from "./hooks";
import type { AccountOut, PlanRow } from "./types";

const field = "min-h-11 min-w-0 rounded-[10px] border border-rule bg-surface px-3 text-sm text-ink disabled:opacity-70 sm:min-h-9";

function Labeled({ label, hint, children }: { label: string; hint?: "advisor.priceEach" | "advisor.people"; children: ReactNode }) {
  return (
    <label className="flex min-w-0 flex-col gap-1 text-[13px] text-dim">
      <span className="flex items-center gap-1.5">{label}{hint && <Explain id={hint} about={label} />}</span>
      {children}
    </label>
  );
}

function sourceWords(plan: PlanRow | undefined, typed: boolean): string {
  if (typed) return ADVISOR.accounts.typed;
  if (plan?.fee_usd_month != null) return ADVISOR.accounts.checked(plan.as_of ? dayLabel(plan.as_of) : "recently");
  return ADVISOR.accounts.unverified;
}

function AccountCard({ orgId, account, plans, groupNames, canEdit }: { orgId: string; account: AccountOut; plans: PlanRow[]; groupNames: Map<string, string>; canEdit: boolean }) {
  const writes = useAdvisorWrites(orgId);
  const guard = useDemoGuard();
  const [planId, setPlanId] = useState(account.plan_id ?? "");
  const [seats, setSeats] = useState(String(account.seats ?? ""));
  const [fee, setFee] = useState(account.fee_usd_month_override === null ? "" : String(account.fee_usd_month_override));
  const [cadence, setCadence] = useState(account.billing_cadence);
  const [renews, setRenews] = useState(account.renewal_date ?? "");
  const [note, setNote] = useState<{ text: string; bad: boolean } | null>(null);
  const plan = plans.find((p) => p.plan_id === planId);
  const needsPrice = plan?.fee_usd_month == null && fee.trim() === "";
  const covers = [...new Set(account.seat_groups.filter((s) => s.effective_to === null).map((s) => groupNames.get(s.group_id)).filter(Boolean) as string[])];

  const save = () => {
    if (guard()) return;
    const feeN = fee.trim() === "" ? null : Number(fee);
    const seatsN = seats.trim() === "" ? null : Number(seats);
    if ((feeN !== null && !(feeN >= 0)) || (seatsN !== null && !(seatsN >= 0))) return setNote({ text: ADVISOR.accounts.saveFail, bad: true });
    writes.patchAccount.mutate(
      { id: account.account_id, body: { plan_id: planId || null, seats: seatsN, fee_usd_month_override: feeN, billing_cadence: cadence as "monthly" | "annual", renewal_date: renews || null } },
      { onSuccess: () => setNote({ text: ADVISOR.accounts.saved, bad: false }), onError: () => setNote({ text: ADVISOR.accounts.saveFail, bad: true }) },
    );
  };

  return (
    <li className="rounded-[12px] border border-rule p-3" data-account={account.name}>
      <h4 className="break-words text-sm font-semibold text-ink">{account.name}</h4>
      {covers.length > 0 && <p className="text-[12px] text-dim">{ADVISOR.accounts.covers(covers.join(", "))}</p>}
      <div className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-5">
        <Labeled label={ADVISOR.accounts.plan}>
          <select aria-label={`${ADVISOR.accounts.plan}: ${account.name}`} disabled={!canEdit} value={planId} onChange={(e) => setPlanId(e.target.value)} className={field}>
            <option value="">{ADVISOR.accounts.pickPlan}</option>
            {plans.map((p) => <option key={p.plan_id} value={p.plan_id}>{p.name}</option>)}
          </select>
        </Labeled>
        <Labeled label={ADVISOR.accounts.seats} hint="advisor.people">
          <input aria-label={`${ADVISOR.accounts.seats}: ${account.name}`} inputMode="numeric" disabled={!canEdit} value={seats} onChange={(e) => setSeats(e.target.value)} className={field} />
        </Labeled>
        <Labeled label={ADVISOR.accounts.priceEach} hint="advisor.priceEach">
          <input
            aria-label={`${ADVISOR.accounts.priceEach}: ${account.name}`}
            inputMode="decimal"
            disabled={!canEdit}
            value={fee}
            placeholder={plan?.fee_usd_month != null ? money(plan.fee_usd_month) : "$"}
            onChange={(e) => setFee(e.target.value)}
            className={`${field} ${needsPrice ? "border-warn" : ""}`}
          />
        </Labeled>
        <Labeled label={ADVISOR.accounts.cadence}>
          <select aria-label={`${ADVISOR.accounts.cadence}: ${account.name}`} disabled={!canEdit} value={cadence} onChange={(e) => setCadence(e.target.value)} className={field}>
            <option value="monthly">{ADVISOR.accounts.monthly}</option>
            <option value="annual">{ADVISOR.accounts.annual}</option>
          </select>
        </Labeled>
        <Labeled label={ADVISOR.accounts.renewal}>
          <input type="date" aria-label={`${ADVISOR.accounts.renewal}: ${account.name}`} disabled={!canEdit} value={renews} onChange={(e) => setRenews(e.target.value)} className={field} />
        </Labeled>
      </div>
      <p className="mt-2 flex flex-wrap items-center gap-1.5 text-[12px] text-dim">
        <span>{ADVISOR.accounts.source}: {sourceWords(plan, fee.trim() !== "")}</span>
        <Explain id="advisor.priceSource" about={`${ADVISOR.accounts.source}, ${account.name}`} />
      </p>
      {needsPrice && (
        <p role="note" className="mt-2 flex items-start gap-1.5 rounded-[10px] bg-warn-soft px-2 py-1.5 text-[13px] text-ink" data-unverified>
          <span>{ADVISOR.accounts.unverified}</span>
          <Explain id="advisor.unverified" about={`${ADVISOR.accounts.priceEach}, ${account.name}`} />
        </p>
      )}
      {canEdit && (
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <span className="flex items-center gap-1.5">
            <Button size="sm" variant="primary" onClick={save} disabled={writes.patchAccount.isPending} aria-label={`${ADVISOR.accounts.save}: ${account.name}`}>{ADVISOR.accounts.save}</Button>
            <Explain id="advisor.saveAccount" about={`${ADVISOR.accounts.save}, ${account.name}`} />
          </span>
          {note && <span role={note.bad ? "alert" : "status"} className={note.bad ? "text-[13px] text-bad" : "text-[13px] text-dim"}>{note.text}</span>}
        </div>
      )}
    </li>
  );
}

function AddAccount({ orgId, plans, groups, onDone }: { orgId: string; plans: PlanRow[]; groups: Array<{ id: string; name: string }>; onDone: () => void }) {
  const writes = useAdvisorWrites(orgId);
  const guard = useDemoGuard();
  const [name, setName] = useState("");
  const [planId, setPlanId] = useState("");
  const [seats, setSeats] = useState("");
  const [fee, setFee] = useState("");
  const [groupId, setGroupId] = useState("");
  const [error, setError] = useState(false);
  const plan = plans.find((p) => p.plan_id === planId);

  const create = () => {
    if (guard()) return;
    const seatsN = seats.trim() === "" ? null : Number(seats);
    const feeN = fee.trim() === "" ? null : Number(fee);
    if (!name.trim() || !plan || (seatsN !== null && !(seatsN >= 0)) || (feeN !== null && !(feeN >= 0))) return setError(true);
    setError(false);
    writes.addAccount.mutate(
      { groupId: groupId || null, body: { name: name.trim(), provider: plan.provider, kind: "seat_group", plan_id: plan.plan_id, seats: seatsN, fee_usd_month_override: feeN, home_group_id: groupId || null } },
      { onSuccess: onDone, onError: () => setError(true) },
    );
  };
  return (
    <div className="rounded-[12px] border border-dashed border-rule-strong p-3" data-testid="add-account">
      <p className="flex items-center gap-1.5 text-sm font-semibold text-ink">{ADVISOR.accounts.adding}<Explain id="advisor.addAccount" about={ADVISOR.accounts.adding} /></p>
      <div className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-5">
        <Labeled label={ADVISOR.accounts.name}><input value={name} onChange={(e) => setName(e.target.value)} className={field} /></Labeled>
        <Labeled label={ADVISOR.accounts.plan}>
          <select aria-label={ADVISOR.accounts.plan} value={planId} onChange={(e) => setPlanId(e.target.value)} className={field}>
            <option value="">{ADVISOR.accounts.pickPlan}</option>
            {plans.map((p) => <option key={p.plan_id} value={p.plan_id}>{p.name}</option>)}
          </select>
        </Labeled>
        <Labeled label={ADVISOR.accounts.seats} hint="advisor.people"><input value={seats} inputMode="numeric" onChange={(e) => setSeats(e.target.value)} className={field} /></Labeled>
        <Labeled label={ADVISOR.accounts.priceEach} hint="advisor.priceEach"><input value={fee} inputMode="decimal" onChange={(e) => setFee(e.target.value)} className={field} /></Labeled>
        <Labeled label={ADVISOR.accounts.group}>
          <select value={groupId} onChange={(e) => setGroupId(e.target.value)} className={field}>
            <option value="">{ADVISOR.accounts.noGroup}</option>
            {groups.map((g) => <option key={g.id} value={g.id}>{g.name}</option>)}
          </select>
        </Labeled>
      </div>
      {error && <p role="alert" className="mt-2 text-[13px] text-bad">{ADVISOR.accounts.saveFail}</p>}
      <div className="mt-3 flex flex-wrap items-center gap-2">
        <Button size="sm" variant="primary" onClick={create} disabled={writes.addAccount.isPending}>{ADVISOR.accounts.create}</Button>
        <Button size="sm" variant="ghost" onClick={onDone}>{ADVISOR.accounts.cancel}</Button>
      </div>
    </div>
  );
}

/** The plans and seats the company pays for. Every cost on the advisor page comes from here. Changing it updates TokenHeron's records only. */
export function AccountsEditor({ orgId, accounts, plans, groups, canEdit }: { orgId: string; accounts: AccountOut[]; plans: PlanRow[]; groups: Array<{ id: string; name: string }>; canEdit: boolean }) {
  const [adding, setAdding] = useState(false);
  const names = new Map(groups.map((g) => [g.id, g.name]));
  const live = accounts.filter((a) => !a.archived);
  return (
    <Panel className="p-4" id="accounts" aria-label={ADVISOR.accounts.title} data-testid="accounts-editor">
      <PanelHeader title={<span className="flex items-center gap-2">{ADVISOR.accounts.title}<Explain id="advisor.accounts" about={ADVISOR.accounts.title} /></span>} />
      <p className="mt-1 text-[13px] text-dim">{ADVISOR.accounts.sentence} {ADVISOR.accounts.includes}</p>
      {live.length === 0 && <p className="mt-3 text-sm text-dim">{ADVISOR.accounts.none}</p>}
      <ul className="mt-3 flex flex-col gap-3">
        {live.map((a) => <AccountCard key={a.account_id} orgId={orgId} account={a} plans={plans} groupNames={names} canEdit={canEdit} />)}
      </ul>
      {canEdit && (
        <div className="mt-3">
          {adding ? <AddAccount orgId={orgId} plans={plans} groups={groups} onDone={() => setAdding(false)} /> : <Button size="sm" onClick={() => setAdding(true)}>{ADVISOR.accounts.add}</Button>}
        </div>
      )}
    </Panel>
  );
}
