import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { usd } from "../../../ui/format";
import { Pill, cx, type Tone } from "../../../ui/primitives";
import { TREE, type HintKey } from "../copy";
import { Explain } from "../shared/Explain";
import { HiddenGroup } from "../shared/HiddenGroup";
import { TrendSpark } from "../shared/TrendSpark";
import { wholePct } from "../shared/format";
import { isShown, type ChildSummary, type ModelShare, type Published } from "./types";

/** A button or link followed by its hint, so no action stands without an explanation. */
export function WithHint({ hint, about, children }: { hint: HintKey; about: string; children: ReactNode }) {
  return (
    <span className="inline-flex items-center gap-1.5">
      {children}
      <Explain id={hint} about={about} />
    </span>
  );
}

// ---- Limit status and plan fit: a pill and a sentence, never colour alone ----------------------
type LimitKey = "lasts" | "at_risk" | "used_up" | "not_stated";
export function limitKey(raw: string | null | undefined): LimitKey {
  const s = (raw ?? "").toLowerCase();
  if (s.includes("risk")) return "at_risk";
  if (s.includes("used")) return "used_up";
  if (s.includes("last")) return "lasts";
  return "not_stated";
}
const LIMIT: Record<LimitKey, { label: string; tone: Tone; hint: HintKey }> = {
  lasts: { label: TREE.limitLasts, tone: "good", hint: "tree.lasts" },
  at_risk: { label: TREE.limitAtRisk, tone: "warn", hint: "tree.atRisk" },
  used_up: { label: TREE.limitUsedUp, tone: "bad", hint: "tree.usedUp" },
  not_stated: { label: TREE.limitNotStated, tone: "neutral", hint: "tree.notStated" },
};

type FitKey = "seems_to_fit" | "bigger_plan" | "cheaper_plan" | "not_enough_data";
export function fitKey(raw: string | null | undefined): FitKey {
  const s = (raw ?? "").toLowerCase();
  if (s.includes("bigger")) return "bigger_plan";
  if (s.includes("cheaper")) return "cheaper_plan";
  if (s.includes("fit")) return "seems_to_fit";
  return "not_enough_data";
}
const FIT: Record<FitKey, { label: string; tone: Tone; hint: HintKey }> = {
  seems_to_fit: { label: TREE.fitFits, tone: "good", hint: "tree.fits" },
  bigger_plan: { label: TREE.fitBigger, tone: "warn", hint: "tree.biggerPlan" },
  cheaper_plan: { label: TREE.fitCheaper, tone: "info", hint: "tree.cheaperPlan" },
  not_enough_data: { label: TREE.fitNotEnough, tone: "neutral", hint: "tree.notEnough" },
};

export function LimitStatus({ raw }: { raw: string | null }) {
  const k = limitKey(raw);
  const v = LIMIT[k];
  return (
    <div data-part="limit" className="flex flex-col gap-1.5">
      <h3 className="flex items-center gap-2 text-[13px] font-semibold text-dim">{TREE.limitTitle}<Explain id="tree.limit" about={TREE.limitTitle} /></h3>
      <p className="flex flex-wrap items-center gap-2 text-sm text-ink">
        <Pill tone={v.tone}>{v.label}</Pill>
        <Explain id={v.hint} about={v.label} />
        <span className="text-dim">{TREE.limitSentence[k]}</span>
      </p>
    </div>
  );
}

export function PlanFit({ raw, to }: { raw: string | null; to: string | null }) {
  const k = fitKey(raw);
  const v = FIT[k];
  return (
    <div data-part="fit" className="flex flex-col gap-1.5">
      <h3 className="flex items-center gap-2 text-[13px] font-semibold text-dim">{TREE.fitTitle}<Explain id="tree.planFit" about={TREE.fitTitle} /></h3>
      <p className="flex flex-wrap items-center gap-2 text-sm text-ink">
        <Pill tone={v.tone}>{v.label}</Pill>
        <Explain id={v.hint} about={v.label} />
        <span className="text-dim">{TREE.fitSentence[k]}</span>
      </p>
      {to && (
        <Link to={to} className="w-fit rounded text-sm font-semibold text-accent underline-offset-2 hover:underline focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent">
          {TREE.checkAdvisor}
        </Link>
      )}
    </div>
  );
}

// ---- Models mix: the top five and the rest, as bars that start at zero ----------------------------
export function ModelsMix({ models }: { models: ModelShare[] }) {
  const sorted = [...models].sort((a, b) => b.share_of_calls - a.share_of_calls);
  const top = sorted.slice(0, 5);
  const rest = sorted.slice(5);
  const rows = rest.length
    ? [...top, { model: TREE.modelsOther, share_of_calls: rest.reduce((s, m) => s + m.share_of_calls, 0), share_of_cost: rest.reduce((s, m) => s + m.share_of_cost, 0) }]
    : top;
  return (
    <div data-part="models" className="flex min-w-0 flex-col gap-2">
      <h3 className="flex items-center gap-2 text-[15px] font-semibold tracking-tight text-ink">{TREE.modelsTitle}<Explain id="tree.modelMix" about={TREE.modelsTitle} /></h3>
      <p className="text-[13px] text-dim">{TREE.modelsSentence}</p>
      {rows.length === 0 ? (
        <p className="text-sm text-dim">{TREE.modelsNone}</p>
      ) : (
        <ul className="flex flex-col gap-2" aria-label={TREE.modelsTitle}>
          {rows.map((m) => (
            <li key={m.model} className="min-w-0">
              <div className="flex items-baseline justify-between gap-2 text-sm">
                <span className="min-w-0 break-words font-medium text-ink">{m.model}</span>
                <span className="tabular shrink-0 text-dim">{TREE.modelLine(wholePct(m.share_of_calls), wholePct(m.share_of_cost))}</span>
              </div>
              <div className="mt-1 h-2 overflow-hidden rounded-full bg-surface-3" aria-hidden>
                <div className="h-full rounded-full bg-accent" style={{ width: `${Math.max(2, Math.round(m.share_of_calls * 100))}%` }} />
              </div>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

// ---- Groups inside ------------------------------------------------------------------------------------
export function ChildrenList({
  items,
  other,
  onOpen,
  extra,
  footer,
}: {
  items: ChildSummary[];
  other: Published | null;
  onOpen: (id: string) => void;
  extra?: ReactNode;
  footer?: ReactNode;
}) {
  return (
    <div data-part="children" className="flex min-w-0 flex-col gap-2">
      <h3 className="flex items-center gap-2 text-[15px] font-semibold tracking-tight text-ink">{TREE.childrenTitle}<Explain id="tree.children" about={TREE.childrenTitle} /></h3>
      {extra}
      {items.length === 0 && !isShown(other) ? (
        <p className="text-sm text-dim">{TREE.childrenNone}</p>
      ) : (
        <ul className="flex flex-col gap-2">
          {items.map((c) => (
            <li key={c.group_id}>
              {isShown(c.published) ? (
                <button
                  type="button"
                  aria-label={TREE.openGroup(c.name)}
                  onClick={() => onOpen(c.group_id)}
                  className={cx("flex min-h-11 w-full items-center justify-between gap-3 rounded-[12px] border border-rule px-3 py-2 text-left text-sm hover:bg-surface-2 focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent")}
                >
                  <span className="min-w-0 break-words font-semibold text-ink">{c.name}{c.trend?.spike && <span title={c.trend.note ?? undefined} className="ml-2 rounded-full bg-warn-soft px-2 py-0.5 text-[12px] font-semibold text-warn">Higher than usual</span>}</span>
                  <span className="flex shrink-0 flex-wrap items-center justify-end gap-2">
                    <TrendSpark trend={c.trend} />
                    {c.published.includes_small_groups && <Pill tone="neutral" icon={false}>{TREE.includesSmallPill}</Pill>}
                    <span className="tabular text-dim">{usd(c.published.figures.cost_usd)}</span>
                  </span>
                </button>
              ) : (
                <div className="flex flex-wrap items-center gap-2">
                  <div className="min-w-0 flex-1"><HiddenGroup name={c.name} variant="row" /></div>
                  <button
                    type="button"
                    aria-label={TREE.openGroup(c.name)}
                    onClick={() => onOpen(c.group_id)}
                    className="min-h-11 rounded-[10px] px-3 text-xs font-semibold text-accent hover:underline focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent sm:min-h-8"
                  >
                    {TREE.openGroup(c.name)}
                  </button>
                </div>
              )}
            </li>
          ))}
          {isShown(other) && (
            <li data-row="other-small-groups" className="flex min-h-11 items-center justify-between gap-3 rounded-[12px] border border-dashed border-rule-strong px-3 py-2 text-sm">
              <span className="flex min-w-0 items-center gap-2">
                <span className="font-semibold text-ink">{TREE.otherSmall}</span>
                <Explain id="tree.other" about={TREE.otherSmall} />
              </span>
              <span className="tabular shrink-0 text-dim">{usd(other.figures.cost_usd)}</span>
            </li>
          )}
        </ul>
      )}
      {footer}
    </div>
  );
}
