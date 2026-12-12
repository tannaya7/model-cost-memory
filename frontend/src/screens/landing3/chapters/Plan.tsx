/** Stop 5: for flat-fee plans, seven vessels fill with light against the daily allowance line. Pick a busy, normal or quiet week. */
import { useEffect, useRef, useState, type CSSProperties } from "react";
import { PLAN, type PlanKey } from "../copy";
import { Chapter, Fig, Lede } from "../parts";

const LIM = (100 / 145) * 200;

export function Plan({ calm }: { calm: boolean }) {
  const [k, setK] = useState<PlanKey>("fits");
  const [active, setActive] = useState(calm);
  const wrap = useRef<HTMLDivElement>(null);

  // The vessels start empty and fill the first time the chart scrolls into view.
  useEffect(() => {
    const el = wrap.current;
    let t = 0;
    const onShown = () => {
      t = window.setTimeout(() => setActive(true), 200);
    };
    el?.addEventListener("shown", onShown);
    return () => {
      el?.removeEventListener("shown", onShown);
      window.clearTimeout(t);
    };
  }, []);

  const d = PLAN.data[k];
  return (
    <Chapter n={5} rule={PLAN.rule} mode="calls" pose="watch" title={PLAN.title}>
      <Lede>{PLAN.lede}</Lede>
      <Fig left={PLAN.fig} />
      <div className="rv" id="plan" ref={wrap}>
        <div className="seg" role="group" aria-label={PLAN.segLabel}>
          {PLAN.weeks.map(([key, label]) => (
            <button key={key} type="button" aria-pressed={k === key} onClick={() => setK(key)}>
              {label}
            </button>
          ))}
        </div>
        <div className={k === "loose" ? "wk loose" : "wk"} id="wk" style={{ "--lim": `${LIM}px` } as CSSProperties}>
          <div className="ln1">
            <span>{PLAN.allowance}</span>
          </div>
          {d.use.map((v, i) => (
            <i key={i} style={{ "--v": active ? `${((v / 145) * 200).toFixed(1)}px` : "0px" } as CSSProperties}>
              <b className={active && v > 100 ? "over" : undefined} />
            </i>
          ))}
        </div>
        <div className="days" aria-hidden="true">
          {PLAN.days.map((x) => (
            <span key={x}>{x}</span>
          ))}
        </div>
        <p className="verdict" id="vd" aria-live="polite">
          {active && (
            <>
              {d.head}
              <small>{d.sub} (sample)</small>
            </>
          )}
        </p>
      </div>
    </Chapter>
  );
}
