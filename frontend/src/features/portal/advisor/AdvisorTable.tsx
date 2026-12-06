import { Link } from "react-router-dom";
import { cx } from "../../../ui/primitives";
import { ADVISOR } from "../copy";
import type { HintKey } from "../copy";
import { Explain } from "../shared/Explain";
import { HiddenGroup } from "../shared/HiddenGroup";
import { RowDepth } from "./AdviceDepth";
import { ConfidenceBadge } from "./ConfidenceBadge";
import { money, savingWords, type GroupPlan } from "./derive";
import { useWhatIf } from "./hooks";
import type { AdvisorRow, PlanRow } from "./types";
import { WhyLine } from "./WhyLine";

const GRID = "lg:grid lg:grid-cols-[minmax(0,1fr)_minmax(0,0.7fr)_minmax(0,1.2fr)_minmax(0,2.2fr)_minmax(0,1.3fr)_minmax(0,1.5fr)] lg:items-start lg:gap-4";

/** A label that only shows on a phone, where the table becomes cards. It keeps the hint, so no number loses its explanation. */
function CellLabel({ text, hint, group }: { text: string; hint?: HintKey; group: string }) {
  return (
    <span className="mb-1 flex items-center gap-1.5 text-[12px] font-semibold text-dim lg:hidden">
      {text}
      {hint && <Explain id={hint} about={`${text}, ${group}`} />}
    </span>
  );
}

/** The column titles on a wide screen. Each carries its hint. */
export function AdvisorHeader() {
  const cols: Array<[string, HintKey | null]> = [
    [ADVISOR.cols.group, null], [ADVISOR.cols.people, "advisor.people"], [ADVISOR.cols.planNow, "advisor.planNow"],
    [ADVISOR.cols.advice, "advisor.advice"], [ADVISOR.cols.tryThis, "advisor.tryThis"], [ADVISOR.cols.result, "advisor.result"],
  ];
  return (
    <div className={cx("hidden border-b border-rule pb-2 text-[12px] font-semibold text-dim", "lg:grid lg:grid-cols-[minmax(0,1fr)_minmax(0,0.7fr)_minmax(0,1.2fr)_minmax(0,2.2fr)_minmax(0,1.3fr)_minmax(0,1.5fr)] lg:gap-4")} aria-hidden={false}>
      {cols.map(([label, hint]) => (
        <span key={label} className="flex items-center gap-1.5">
          {label}
          {hint && <Explain id={hint} about={label} />}
        </span>
      ))}
    </div>
  );
}

function planLabel(p: PlanRow, groupFee: number | null, isCurrent: boolean): string {
  const fee = p.fee_usd_month ?? (isCurrent ? groupFee : null);
  return `${p.name} (${fee === null ? "type the price" : ADVISOR.perSeat(money(fee))})`;
}

export function AdvisorRowView({
  orgId, row, current, plans, tryPlanId, onTry, accountsHref,
}: {
  orgId: string;
  row: AdvisorRow;
  current: GroupPlan | undefined;
  plans: PlanRow[];
  tryPlanId: string | null;
  onTry: (planId: string | null) => void;
  accountsHref: string;
}) {
  const hidden = row.status !== "shown";
  const changed = tryPlanId !== null && tryPlanId !== current?.planId;
  const chosen = plans.find((p) => p.plan_id === tryPlanId) ?? null;
  const priceUnknown = changed && chosen !== null && chosen.fee_usd_month === null && !current?.typed;
  const what = useWhatIf(orgId, changed && !priceUnknown && tryPlanId ? [{ group_id: row.group_id, plan_id: tryPlanId }] : []);
  const w = changed && !priceUnknown ? what.data : undefined;

  const select = (
    <>
      <CellLabel text={ADVISOR.cols.tryThis} hint="advisor.tryThis" group={row.group_name} />
      <select
        aria-label={`${ADVISOR.cols.tryThis}: ${row.group_name}`}
        value={tryPlanId ?? ""}
        onChange={(e) => onTry(e.target.value || null)}
        className="min-h-11 w-full min-w-0 rounded-[10px] border border-rule bg-surface px-2 text-sm text-ink focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent lg:min-h-9"
      >
        <option value="">{ADVISOR.keepToday}{current?.planName ? ` (${current.planName})` : ""}</option>
        {plans.filter((p) => p.plan_id !== current?.planId).map((p) => <option key={p.plan_id} value={p.plan_id}>{planLabel(p, null, false)}</option>)}
      </select>
    </>
  );

  const result = (
    <>
      <CellLabel text={ADVISOR.cols.result} hint="advisor.result" group={row.group_name} />
      <div aria-live="polite" className="text-sm" data-result={row.group_name}>
        {!changed && <p className="text-dim">{ADVISOR.noChange}</p>}
        {priceUnknown && (
          <p className="text-dim">
            {ADVISOR.typePrice}{" "}
            <Link to={accountsHref} className="font-semibold text-accent underline-offset-2 hover:underline">{ADVISOR.typePriceLink}</Link>
          </p>
        )}
        {changed && !priceUnknown && !w && what.isPending && <p className="text-dim">...</p>}
        {changed && !priceUnknown && what.isError && <p className="text-bad">{ADVISOR.applyFail}</p>}
        {w && w.cost_now_usd !== null && w.cost_then_usd !== null && <TryResult w={w} />}
        {w && w.cost_now_usd === null && <p className="text-dim">{ADVISOR.typePrice}</p>}
      </div>
    </>
  );

  if (hidden) {
    return (
      <li className="border-b border-rule py-3 last:border-0" data-row={row.group_name} data-hidden-row>
        <div className={GRID}>
          <div className="min-w-0 lg:col-span-3">
            <HiddenGroup name={row.group_name} variant="row" />
          </div>
          <div className="min-w-0 lg:col-span-1">
            <p className="flex items-start gap-1.5 text-[13px] text-dim">
              <span><span className="font-semibold text-ink">{ADVISOR.noAdvice}.</span> {ADVISOR.noAdviceWhy}</span>
              <Explain id="advisor.noAdvice" about={`${ADVISOR.noAdvice}, ${row.group_name}`} />
            </p>
          </div>
          <div className="min-w-0 max-lg:mt-3">{select}</div>
          <div className="min-w-0 max-lg:mt-3">{result}</div>
        </div>
      </li>
    );
  }

  const base = row.saving_base_usd;
  const own = base !== null ? savingWords(base, row.saving_low_usd, row.saving_high_usd) : null;
  return (
    <li className="border-b border-rule py-4 last:border-0" data-row={row.group_name}>
      <div className={GRID}>
        <div className="min-w-0">
          <h3 className="break-words text-[15px] font-semibold text-ink">{row.group_name}</h3>
        </div>
        <div className="min-w-0 max-lg:mt-2">
          <CellLabel text={ADVISOR.cols.people} hint="advisor.people" group={row.group_name} />
          <p className="text-sm text-ink">{current?.seats != null ? ADVISOR.people(current.seats) : "-"}</p>
        </div>
        <div className="min-w-0 max-lg:mt-2">
          <CellLabel text={ADVISOR.cols.planNow} hint="advisor.planNow" group={row.group_name} />
          <p className="text-sm text-ink">{current?.planName ?? ADVISOR.noPlan}</p>
          {current?.fee != null && <p className="text-[12px] text-dim">{ADVISOR.perSeat(money(current.fee))}</p>}
          {row.cost_now_usd !== null ? (
            <p className="tabular text-[12px] text-dim">{ADVISOR.monthly(money(row.cost_now_usd))}</p>
          ) : (
            <p className="text-[12px] font-semibold text-warn">{ADVISOR.typePrice}</p>
          )}
        </div>
        <div className="min-w-0 max-lg:mt-3">
          <CellLabel text={ADVISOR.cols.advice} hint="advisor.advice" group={row.group_name} />
          <p className="text-sm text-ink">{row.advice}</p>
          {own && own.kind !== "same" && (
            <p className="mt-1 text-sm font-semibold text-accent-2" data-advice-saving>
              {own.headline}.{own.range ? ` ${own.range}` : ""}
            </p>
          )}
          {row.confidence && <div className="mt-2"><ConfidenceBadge confidence={row.confidence} group={row.group_name} /></div>}
          <WhyLine reasons={row.why} group={row.group_name} />
          <RowDepth row={row} />
        </div>
        <div className="min-w-0 max-lg:mt-3">{select}</div>
        <div className="min-w-0 max-lg:mt-3">{result}</div>
      </div>
    </li>
  );
}

function TryResult({ w }: { w: NonNullable<ReturnType<typeof useWhatIf>["data"]> }) {
  const delta = (w.cost_now_usd ?? 0) - (w.cost_then_usd ?? 0);
  const words = savingWords(delta, w.saving_low_usd, w.saving_high_usd);
  const cheaper = delta > 0;
  return (
    <div className="flex flex-col gap-1">
      <p className={cx("font-semibold", words.kind === "saves" ? "text-accent-2" : "text-ink")}>
        {words.headline}.
      </p>
      {words.range && <p className="text-[13px] text-dim">{words.range}</p>}
      <p className="tabular text-[12px] text-dim">{ADVISOR.monthly(money(w.cost_then_usd ?? 0))}. {ADVISOR.estimate}.</p>
      {cheaper && (
        <p role="note" className="flex items-start gap-1.5 rounded-[10px] bg-warn-soft px-2 py-1.5 text-[12px] text-ink" data-warning="cheaper">
          <span>{ADVISOR.cheaperWarning}</span>
          <Explain id="advisor.cheaperWarning" about="the warning about a cheaper plan" />
        </p>
      )}
    </div>
  );
}
