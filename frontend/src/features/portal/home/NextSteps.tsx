import { ButtonLink, Panel, PanelHeader } from "../../../ui/primitives";
import type { NextStep } from "../api/types";
import { HOME } from "../copy";
import { Explain } from "../shared/Explain";
import { usePortal } from "../shell/context";

/** Up to three steps that help most, best first. Each has one button that says what it does. */
export function NextSteps({ steps }: { steps: NextStep[] }) {
  const { base } = usePortal();
  return (
    <Panel className="p-4" aria-label={HOME.next.title}>
      <PanelHeader title={<span className="flex items-center gap-2">{HOME.next.title}<Explain id="home.next" about={HOME.next.title} /></span>} />
      {steps.length === 0 ? (
        <p className="mt-3 text-sm text-dim">{HOME.next.none}</p>
      ) : (
        <ol className="mt-3 flex flex-col gap-3">
          {steps.slice(0, 3).map((s, i) => (
            <li key={s.id} className="flex flex-col gap-2 rounded-[10px] border border-rule p-3">
              <p className="text-sm text-ink"><span className="mr-2 font-semibold text-accent">{i + 1}</span>{s.text}</p>
              {s.to && s.action_label ? <div><ButtonLink to={`${base}${s.to}`} size="sm" variant="secondary">{s.action_label}</ButtonLink></div> : null}
            </li>
          ))}
        </ol>
      )}
    </Panel>
  );
}
