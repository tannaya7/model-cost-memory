/** Cost-only ideas: cheaper models of any provider, for a task whose calls look light. Never proof; the way to find out is a trial. */
import { useP } from "../../app/project";
import { usePlan } from "../../features/plan/usePlan";
import { MISSING_TEXT } from "../../features/plan/notOnPlan";
import { usd } from "../../ui/format";
import { ButtonLink, Pill } from "../../ui/primitives";
import { NotOnYourPlan } from "../../ui/NotOnYourPlan";
import { IDEA_EVIDENCE, IDEA_LABEL, type CostIdeas } from "./costIdeas";
import { modelLink } from "./profile/modelLinks";

export function CostIdeasList({ result, job }: { result: CostIdeas; job: string }) {
  const p = useP();
  const { has } = usePlan();
  const trials = has("retest");
  return (
    <section aria-label="Cost-only ideas" data-testid="cost-ideas" className="flex flex-col gap-3">
      <h2 className="text-lg font-semibold">Cheaper models worth a look</h2>
      {result.ideas.length === 0 ? (
        <p className="text-sm text-dim">{result.none}</p>
      ) : (
        <>
          <p className="max-w-2xl text-xs text-muted">{IDEA_EVIDENCE} Estimates use list prices and your last calls. It is up to you; nothing changes unless you change it.</p>
          <ul className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
            {result.ideas.map((i) => {
              const link = modelLink(i.model);
              return (
                <li key={i.model} className="panel flex flex-col gap-2 p-4">
                  <div className="flex flex-wrap items-center gap-2">
                    <Pill tone="info">{IDEA_LABEL}</Pill>
                    <span className="text-[11px] text-muted">Not tested on your work yet</span>
                  </div>
                  <p className="font-mono text-sm font-semibold text-ink">{i.model} <span className="font-sans text-xs font-normal text-muted">({i.provider})</span></p>
                  <p className="text-sm text-ink">About {usd(i.monthlySavingUsd)} a month less than now ({Math.round(i.savingShare * 100)}%), as an estimate at list prices.</p>
                  <ul className="ml-4 list-disc text-xs text-dim">
                    {i.reasons.map((r) => <li key={r}>{r}</li>)}
                  </ul>
                  <p className="text-xs font-semibold text-ink">Your choice.</p>
                  <div className="mt-1 flex flex-wrap items-center gap-3">
                    {trials && <ButtonLink size="sm" variant="primary" to={p(`/retest?job=${encodeURIComponent(job)}&model=${encodeURIComponent(i.model)}`)}>Start a trial</ButtonLink>}
                    {link && <a href={link.url} target="_blank" rel="noopener noreferrer" className="text-xs font-semibold text-accent hover:underline">{link.label}</a>}
                  </div>
                </li>
              );
            })}
          </ul>
          {!trials && <NotOnYourPlan what="Trials are not on your plan" why="A trial is how you would find out if one of these is good enough. Everything else here still works." missing={[MISSING_TEXT.retest]} />}
        </>
      )}
    </section>
  );
}
