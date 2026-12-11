/** Figure 1: one AI call as TokenHeron sees it. A thin scan line reads the rows; the users' words stay sealed. */
import { useEffect, useRef, useState } from "react";
import { CONNECT } from "./copy";
import { Fig } from "./parts";
import { Seal } from "./Chrome";

type View = "sees" | "never";

export function Receipt({ calm }: { calm: boolean }) {
  const [view, setView] = useState<View>("sees");
  const wrap = useRef<HTMLDivElement>(null);
  const scan = useRef<HTMLElement>(null);
  const slip = useRef<HTMLDivElement>(null);
  const timers = useRef<number[]>([]);

  const read = () => {
    if (calm) return;
    const s = scan.current;
    const rows = slip.current?.querySelectorAll<HTMLElement>(".row");
    if (!s || !rows) return;
    timers.current.forEach((t) => window.clearTimeout(t));
    timers.current = [];
    s.classList.remove("go");
    void s.offsetWidth;
    s.classList.add("go");
    rows.forEach((r, i) => {
      r.classList.remove("lk");
      timers.current.push(window.setTimeout(() => r.classList.add("lk"), 300 + i * 330));
    });
  };
  const readRef = useRef(read);
  readRef.current = read;

  useEffect(() => {
    const el = wrap.current;
    const rows = slip.current?.querySelectorAll<HTMLElement>(".row");
    if (calm) rows?.forEach((r) => r.classList.add("lk"));
    let t = 0;
    const onShown = () => {
      t = window.setTimeout(() => readRef.current(), 300);
    };
    el?.addEventListener("shown", onShown);
    const pending = timers.current;
    return () => {
      el?.removeEventListener("shown", onShown);
      window.clearTimeout(t);
      pending.forEach((x) => window.clearTimeout(x));
    };
  }, [calm]);

  const pick = (v: View) => {
    setView(v);
    if (v === "sees") window.setTimeout(read, 0);
    else {
      scan.current?.classList.remove("go");
      slip.current?.querySelectorAll(".row").forEach((r) => r.classList.remove("lk"));
    }
  };

  return (
    <>
      <Fig left={CONNECT.fig} right={CONNECT.sample} />
      <div className="rv" id="rc" data-v={view} ref={wrap}>
        <div className="tabs" role="group" aria-label={CONNECT.tabsLabel}>
          {CONNECT.tabs.map(([k, label]) => (
            <button key={k} type="button" aria-pressed={view === k} onClick={() => pick(k)}>
              {label}
            </button>
          ))}
        </div>
        <div className="slip" ref={slip}>
          <i className="scan" aria-hidden="true" ref={scan} />
          {CONNECT.slipRows.map(([k, v]) => (
            <div className="row" key={k}>
              <span>{k}</span>
              <b>{v}</b>
            </div>
          ))}
          <div className="words">
            <span className="seal" aria-hidden="true">
              <Seal text={CONNECT.sealed} />
            </span>
            <small>{CONNECT.words}</small>
            <p>
              <span>{CONNECT.quote}</span>
            </p>
          </div>
          <span className="stamp">{CONNECT.stamp}</span>
        </div>
      </div>
      <p className="sub rv" style={{ marginTop: 20 }} aria-live="polite" id="rcn">
        {view === "sees" ? CONNECT.noteSees : CONNECT.noteNever}
      </p>
    </>
  );
}
