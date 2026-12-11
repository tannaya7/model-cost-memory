/** Stop 3: each task has a price tag and a quality score; when a cheaper model does as well, the heron strikes and the saving is caught. */
import type { CSSProperties } from "react";
import { WATCH } from "../copy";
import { Chapter, Fig, Lede } from "../parts";

export function Watch() {
  return (
    <Chapter n={3} rule={WATCH.rule} mode="tasks" pose="watch" title={WATCH.title}>
      <Lede>
        {WATCH.lede} <b>{WATCH.ledeBold}</b> {WATCH.ledeEnd}
      </Lede>
      <Fig left={WATCH.fig} />
      <div id="tbw" className="rv">
        <table className="tb">
          <caption className="sr">{WATCH.caption}</caption>
          <thead>
            <tr>
              <th>{WATCH.head[0]}</th>
              <th style={{ width: "38%" }}>{WATCH.head[1]}</th>
              <th>{WATCH.head[2]}</th>
            </tr>
          </thead>
          <tbody>
            {WATCH.rows.map(([name, w, cost, q, hot]) => (
              <tr key={name} className={hot ? "hot" : undefined}>
                <td>{name}</td>
                <td>
                  <span className={hot ? "bar mk" : "bar"} style={{ "--w": `${w}%` } as CSSProperties} />
                  <span className="am">{cost}</span>
                </td>
                <td className="q">{q}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="strike rv" data-pose="strike" id="stk">
        <p className="fig" style={{ color: "inherit", opacity: 0.7 }}>
          <span>{WATCH.strikeKicker}</span>
          <span>Estimate</span>
        </p>
        <h3>{WATCH.strikeTitle}</h3>
        <div className="big">{WATCH.strikeBig}</div>
        <p style={{ margin: "8px 0 0" }}>{WATCH.strikeText}</p>
        <div className="chips">
          {WATCH.chips.map((t) => (
            <span className="chip" key={t}>
              {t}
            </span>
          ))}
        </div>
      </div>
      <p className="caught rv" data-pose="catch">
        {WATCH.caught}
      </p>
    </Chapter>
  );
}
