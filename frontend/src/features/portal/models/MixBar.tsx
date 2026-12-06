import { MODELS } from "../copy";
import { PALETTE, pctText } from "./derive";
import type { ModelShare } from "./types";

/** One stacked bar. Each piece is a model; its name and percent are written next to the bar. */
export function MixBar({ shares, label, measure }: { shares: Array<{ model: string; share: number }>; label: string; measure: "calls" | "spend" }) {
  const total = shares.reduce((a, s) => a + s.share, 0) || 1;
  return (
    <div className="min-w-0">
      <div role="img" aria-label={`${label}: ${shares.map((s) => `${s.model} ${pctText(s.share)}`).join(", ")}`} className="flex h-3 w-full overflow-hidden rounded-full bg-surface-3" data-measure={measure}>
        {shares.map((s, i) => <span key={s.model} style={{ width: `${(s.share / total) * 100}%`, background: PALETTE[i % PALETTE.length] }} />)}
      </div>
      <ul className="mt-1.5 flex flex-wrap gap-x-3 gap-y-0.5 text-[12px] text-dim">
        {shares.map((s, i) => (
          <li key={s.model} className="flex items-center gap-1">
            <span aria-hidden className="inline-block h-2 w-2 rounded-full" style={{ background: PALETTE[i % PALETTE.length] }} />
            <span className="font-mono">{s.model === "Other" ? MODELS.other : s.model}</span> <span className="tabular">{pctText(s.share)}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

export const toBar = (models: ModelShare[], pick: (m: ModelShare) => number) => models.map((m) => ({ model: m.model, share: pick(m) }));
