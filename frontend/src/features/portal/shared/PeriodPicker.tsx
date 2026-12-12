import { useSearchParams } from "react-router-dom";
import { Segmented } from "../../../ui/primitives";
import type { Period } from "../api/types";
import { PERIODS, SHARED } from "../copy";
import { Explain } from "./Explain";

const VALID = new Set<string>(PERIODS.map((p) => p.value));

/** The period lives in the address (?period=30d), so a shared link shows the same numbers. Default: 30 days. */
export function usePeriod(): [Period, (p: Period) => void] {
  const [params, setParams] = useSearchParams();
  const raw = params.get("period") ?? "";
  const value: Period = VALID.has(raw) ? (raw as Period) : "30d";
  const set = (p: Period) =>
    setParams((prev) => {
      const next = new URLSearchParams(prev);
      next.set("period", p);
      return next;
    }, { replace: true });
  return [value, set];
}

export function PeriodPicker({ value, onChange }: { value: Period; onChange: (p: Period) => void }) {
  return (
    <div className="flex max-w-full items-center gap-2">
      <div className="min-w-0 max-w-full overflow-x-auto" data-testid="period-scroll">
        <Segmented<Period> label={SHARED.periodLabel} value={value} options={PERIODS} onChange={onChange} />
      </div>
      <Explain id="home.period" about={SHARED.periodLabel} />
    </div>
  );
}
