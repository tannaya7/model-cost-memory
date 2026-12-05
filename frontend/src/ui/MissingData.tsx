import type { ReactNode } from "react";

/** "Why is this not here": what is missing, why, and what to do. Never a blank box, never a silent gap. */
export function MissingData({ what, why, how, children, testId = "missing-data" }: { what: string; why: string; how?: string; children?: ReactNode; testId?: string }) {
  return (
    <div className="flex flex-col gap-1.5 rounded-[12px] border border-rule bg-surface-2/50 p-4 text-sm text-dim" data-testid={testId}>
      <p className="font-semibold text-ink">{what}</p>
      <p>{why}</p>
      {how && <p>{how}</p>}
      {children}
    </div>
  );
}
