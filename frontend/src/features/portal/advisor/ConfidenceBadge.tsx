import { Pill, type Tone } from "../../../ui/primitives";
import { ADVISOR } from "../copy";
import { Explain } from "../shared/Explain";
import type { Confidence } from "./types";

const TONE: Record<Confidence, Tone> = { high: "good", medium: "info", low: "warn" };

/** "Confidence: Medium" in words, with a hint. Low means a hint only and is left out of the company total. */
export function ConfidenceBadge({ confidence, group }: { confidence: Confidence; group: string }) {
  return (
    <span className="inline-flex flex-wrap items-center gap-1.5" data-confidence={confidence}>
      <Pill tone={TONE[confidence]}>{ADVISOR.confidence[confidence]}</Pill>
      <Explain id="advisor.confidence" about={`${ADVISOR.confidence[confidence]}, ${group}`} />
      {confidence === "low" && <span className="text-[12px] text-dim">{ADVISOR.lowHint}</span>}
    </span>
  );
}
