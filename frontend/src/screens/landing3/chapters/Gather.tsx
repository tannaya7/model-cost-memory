/** Stop 2: calls that look alike swim together into named groups. The dots, rings and names are drawn by the glow engine into the empty groups below. */
import { GATHER } from "../copy";
import { Chapter, Fig, Lede } from "../parts";

export function Gather() {
  return (
    <Chapter n={2} rule={GATHER.rule} mode="groups" pose="watch" title={GATHER.title}>
      <Lede>
        {GATHER.lede1}
        <b>{GATHER.ledeBold}</b>
        {GATHER.lede2}
      </Lede>
      <Fig left={GATHER.fig} />
      <div id="gsc" className="rv">
        <svg className="gsv" viewBox="0 0 720 310" role="img" aria-label={GATHER.svgLabel}>
          <g id="gdots" />
          <g id="gl" />
        </svg>
      </div>
      <p className="sub rv">
        <span className="chip v">{GATHER.chipNew}</span>
        {GATHER.newText} <span className="chip">{GATHER.chipThen}</span>
        {GATHER.thenText}
      </p>
    </Chapter>
  );
}
