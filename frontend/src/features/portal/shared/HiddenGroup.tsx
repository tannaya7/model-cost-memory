import { useId, useState } from "react";
import { cx, Pill } from "../../../ui/primitives";
import { HINTS, STATES } from "../copy";
import { Explain } from "./Explain";

function Lock() {
  return (
    <svg width="16" height="16" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth={1.6} strokeLinecap="round" strokeLinejoin="round" aria-hidden>
      <rect x="4.5" y="9" width="11" height="8" rx="2" />
      <path d="M7 9V6.5a3 3 0 0 1 6 0V9" />
    </svg>
  );
}

/**
 * The one component for a group whose numbers are hidden. It says "fewer than 5 people", never how many,
 * and never shows a number or a "total minus the others" figure. Used in lists ("row") and as a block ("card").
 */
export function HiddenGroup({ name, variant = "card" }: { name: string; variant?: "row" | "card" }) {
  const [more, setMore] = useState(false);
  const id = useId();
  return (
    <div
      data-hidden-group={name}
      className={cx(
        "rounded-[12px] border border-dashed border-rule-strong bg-surface-2/50",
        variant === "row" ? "flex flex-wrap items-center gap-x-3 gap-y-1 px-3 py-2" : "flex flex-col gap-2 p-4",
      )}
    >
      <div className="flex min-w-0 flex-wrap items-center gap-2">
        <span className="text-dim"><Lock /></span>
        <span className="min-w-0 break-words text-sm font-semibold text-ink">{name}</span>
        <Pill tone="neutral" icon={false}>{STATES.hiddenPill}</Pill>
        <Explain id="home.hiddenPill" about={`${name}, ${STATES.hiddenPill}`} />
      </div>
      <p className="text-[13px] text-dim">
        {STATES.hiddenReason}{" "}
        <button
          type="button"
          aria-expanded={more}
          aria-controls={id}
          onClick={() => setMore((m) => !m)}
          className="rounded font-semibold text-accent underline-offset-2 hover:underline focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
        >
          {STATES.hiddenWhyButton}
        </button>
      </p>
      {more && (
        <p id={id} className="text-[13px] text-dim">
          {HINTS["shared.hiddenWhy"]} {STATES.hiddenWhyMore}
        </p>
      )}
    </div>
  );
}
