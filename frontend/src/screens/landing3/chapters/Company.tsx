/** Stop 6: a sample company as a tree of light. Switch who is looking; unseen branches go dark and groups under 5 stay in the fog.
 *  The tree itself is drawn by the glow engine into the empty groups below. */
import { useState, type RefObject } from "react";
import { COMPANY, type ViewKey } from "../copy";
import type { GlowEngine } from "../glow/engine";
import { useTreeView } from "../hooks";
import { Chapter, Fig, Lede } from "../parts";

export function Company({ engine }: { engine: RefObject<GlowEngine | null> & { current: GlowEngine | null } }) {
  const [view, setView] = useState<ViewKey>("adm");
  useTreeView(engine, view);
  return (
    <Chapter n={6} rule={COMPANY.rule} mode="groups" pose="watch" title={COMPANY.title}>
      <Lede>
        {COMPANY.lede} <b>{COMPANY.ledeBold}</b>
      </Lede>
      <Fig left={COMPANY.fig} />
      <div className="seg rv" role="group" aria-label={COMPANY.viewLabel} id="vw">
        {COMPANY.views.map(([k, label]) => (
          <button key={k} type="button" aria-pressed={view === k} onClick={() => setView(k)}>
            {label}
          </button>
        ))}
      </div>
      <div className="rv" id="tr" data-view={view}>
        <svg className="tsv" id="tsv" viewBox="0 0 800 330" role="img" aria-label={COMPANY.svgLabel}>
          <g id="edges" />
          <g id="nodes" />
        </svg>
        <p className="sub" id="trn" aria-live="polite" style={{ marginTop: 10 }}>
          {COMPANY.notes[view]}
        </p>
      </div>
      <ul className="facts rv">
        {COMPANY.facts.map(([b, text, x]) => (
          <li key={b}>
            <b className={x ? "x" : undefined}>{b}</b>
            {text}
          </li>
        ))}
      </ul>
    </Chapter>
  );
}
