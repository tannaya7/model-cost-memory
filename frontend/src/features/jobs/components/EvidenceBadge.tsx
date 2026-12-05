/** Says what kind of evidence a pass rate rests on. Shown next to a pass rate so a format check is never read as correctness. */
import { CHECK_KIND_LABELS } from "../checkKinds";

export const RULE_CHECK_LABEL = CHECK_KIND_LABELS.RULES;

export function EvidenceBadge({ kind, label }: { kind: string; label?: string }) {
  if (kind !== "RULES" && kind !== "rule_check") return null;
  return (
    <span data-testid="evidence-badge" className="inline-flex items-center rounded-full border border-warn/40 bg-warn-soft px-2.5 py-0.5 text-[11px] font-semibold text-warn">
      {label ?? RULE_CHECK_LABEL}
    </span>
  );
}
