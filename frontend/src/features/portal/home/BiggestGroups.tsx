import { Link } from "react-router-dom";
import { ButtonLink, Panel, PanelHeader } from "../../../ui/primitives";
import { usd } from "../../../ui/format";
import type { BiggestGroup } from "../api/types";
import { HOME } from "../copy";
import { Explain } from "../shared/Explain";
import { HiddenGroup } from "../shared/HiddenGroup";
import { TrendSpark } from "../shared/TrendSpark";
import { wholePct } from "../shared/format";
import { usePortal } from "../shell/context";

/** The top groups by spend. A hidden group gets the hidden row and never a figure. */
export function BiggestGroups({ groups, smallerUsd }: { groups: BiggestGroup[]; smallerUsd: number | null }) {
  const { base } = usePortal();
  return (
    <Panel className="p-4" aria-label={HOME.biggest.title}>
      <PanelHeader title={<span className="flex items-center gap-2">{HOME.biggest.title}<Explain id="home.biggest" about={HOME.biggest.title} /></span>} />
      {groups.length === 0 ? (
        <p className="mt-3 text-sm text-dim">{HOME.biggest.none}</p>
      ) : (
        <ul className="mt-3 flex flex-col gap-2">
          {groups.map((g) => (
            <li key={g.id}>
              {g.status === "hidden" ? (
                <HiddenGroup name={g.name} variant="row" />
              ) : (
                <Link
                  to={`${base}/tree?node=${encodeURIComponent(g.id)}`}
                  aria-label={HOME.biggest.open(g.name)}
                  className="block rounded-[10px] px-2 py-1.5 hover:bg-surface-2 focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent"
                >
                  <span className="flex items-baseline justify-between gap-3 text-sm">
                    <span className="min-w-0 break-words font-semibold text-ink">
                      {g.name}
                      {g.spike_note && <span title={g.spike_note} className="ml-2 rounded-full bg-warn-soft px-2 py-0.5 text-[12px] font-semibold text-warn">Higher than usual</span>}
                      {g.includes_smaller_groups && <span className="ml-1 text-[12px] font-normal text-dim">({HOME.biggest.includes})</span>}
                    </span>
                    <span className="tabular shrink-0 text-ink">{usd(g.spend_usd)} <span className="text-dim">({wholePct(g.share)})</span></span>
                  </span>
                  {g.trend && <TrendSpark trend={g.trend} className="mt-1" />}
                  <span aria-hidden className="mt-1 block h-1.5 overflow-hidden rounded-full bg-surface-3">
                    <span className="block h-full rounded-full bg-accent" style={{ width: `${Math.max(2, Math.round(g.share * 100))}%` }} />
                  </span>
                </Link>
              )}
            </li>
          ))}
          {smallerUsd !== null && (
            <li className="flex items-center justify-between gap-3 px-2 py-1.5 text-sm">
              <span className="flex items-center gap-2 text-dim">{HOME.biggest.smaller}<Explain id="home.smaller" about={HOME.biggest.smaller} /></span>
              <span className="tabular text-ink">{usd(smallerUsd)}</span>
            </li>
          )}
        </ul>
      )}
      <div className="mt-3"><ButtonLink to={`${base}/tree`} size="sm">{HOME.biggest.all}</ButtonLink></div>
    </Panel>
  );
}
