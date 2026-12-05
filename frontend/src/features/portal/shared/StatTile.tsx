import type { ReactNode } from "react";
import { Panel, cx } from "../../../ui/primitives";
import type { HintKey } from "../copy";
import { Explain } from "./Explain";

/**
 * One headline number: what it is (label), the number, what it includes (units line), and a hint.
 * `hint` is required: a number nobody can explain does not ship (a test also checks every use).
 * `tone="save"` is the magenta tile for money you could keep.
 */
export function StatTile({
  label,
  value,
  includes,
  hint,
  tone = "plain",
  children,
}: {
  label: string;
  value: ReactNode;
  /** What the total includes, in words ("at list price, not an invoice"). */
  includes?: ReactNode;
  hint: HintKey;
  tone?: "plain" | "save";
  children?: ReactNode;
}) {
  return (
    <Panel as="article" className={cx("h-full p-4", tone === "save" && "border-accent-2/40")} data-tile={label}>
      <div className="flex items-center justify-between gap-2">
        <h3 className={cx("text-[13px] font-semibold", tone === "save" ? "text-accent-2" : "text-dim")}>{label}</h3>
        <Explain id={hint} about={label} />
      </div>
      <p className={cx("tabular mt-2 break-words text-2xl font-semibold leading-tight tracking-tight sm:text-[28px]", tone === "save" ? "text-accent-2 motion-safe:animate-[pulse_1.2s_ease-out_1]" : "text-ink")}>{value}</p>
      {includes && <p className="mt-1 text-[13px] text-dim">{includes}</p>}
      {children && <div className="mt-3">{children}</div>}
    </Panel>
  );
}
