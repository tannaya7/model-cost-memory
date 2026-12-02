import { Pill } from "../../ui/primitives";
import { HEALTH_FLAG_TEXT, healthFlagsOf } from "./types";

/** Small neutral pills, one per warning sign on a call. Neutral on purpose: this is not a pass or a fail. */
export function HealthFlagPills({ run }: { run: object }) {
  const flags = healthFlagsOf(run);
  if (flags.length === 0) return null;
  return (
    <span className="inline-flex flex-wrap items-center gap-1" data-testid="health-flags">
      {flags.map((f) => <Pill key={f} tone="neutral" icon={false}>{HEALTH_FLAG_TEXT[f]}</Pill>)}
    </span>
  );
}
