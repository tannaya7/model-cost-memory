import { useId, useState } from "react";
import { Link } from "react-router-dom";
import { Button, ButtonLink, Panel } from "../../../ui/primitives";
import { MODELS } from "../copy";
import { Explain } from "../shared/Explain";
import { money } from "../advisor/derive";
import { savingIn } from "./derive";

/** One suggestion in plain words: where a smaller model may do, the saving, and the two facts we used. Group level only. */
export function NudgeCard({ group, nudge, topModel, canTry, retestHref }: { group: string; nudge: string; topModel: string | null; canTry: boolean; retestHref: string }) {
  const [open, setOpen] = useState(false);
  const id = useId();
  const { usd, text } = savingIn(nudge);
  return (
    <Panel as="article" className="p-4" data-nudge={group}>
      <div className="flex flex-wrap items-start justify-between gap-2">
        <h3 className="min-w-0 break-words text-[15px] font-semibold text-ink">{MODELS.nudgeTitle(group)}</h3>
        {usd !== null && (
          <span className="flex items-center gap-1.5 text-sm font-semibold text-accent-2">
            {MODELS.saves(money(usd))}
            <Explain id="models.card" about={`${MODELS.saves(money(usd))}, ${group}`} />
          </span>
        )}
      </div>
      <p className="mt-2 flex items-start gap-1.5 text-sm text-dim">
        <span>{text}</span>
        <Explain id="models.facts" about={`the facts used for ${group}`} />
      </p>
      <div className="mt-3 flex flex-wrap items-center gap-3">
        <span className="flex items-center gap-1.5">
          <Button size="sm" aria-expanded={open} aria-controls={id} onClick={() => setOpen((o) => !o)}>{MODELS.howButton}</Button>
          <Explain id="models.how" about={`${MODELS.howButton}, ${group}`} />
        </span>
        {canTry && (
          <span className="flex items-center gap-1.5">
            <ButtonLink to={retestHref} size="sm" variant="primary">{MODELS.tryFirst}</ButtonLink>
            <Explain id="models.tryFirst" about={`${MODELS.tryFirst}, ${group}`} />
          </span>
        )}
        {topModel && (
          <span className="flex items-center gap-1.5 text-[13px]">
            <Link to="/models" className="font-semibold text-accent underline-offset-2 hover:underline">{MODELS.seeModel(topModel)}</Link>
            <Explain id="models.details" about={`${MODELS.seeModels}, ${group}`} />
          </span>
        )}
      </div>
      {open && <p id={id} className="mt-2 rounded-[10px] bg-surface-2 px-3 py-2 text-[13px] text-dim">{MODELS.how}</p>}
    </Panel>
  );
}
