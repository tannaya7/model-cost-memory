/** Stop 4: a heads-up before the bill. The spend line draws itself; the spike is a flare of light. Then the same message as it lands in Slack or Teams. */
import { HEADSUP } from "../copy";
import { Chapter, Fig, Lede } from "../parts";

export function HeadsUp() {
  return (
    <Chapter n={4} rule={HEADSUP.rule} mode="tasks" pose="stand" title={HEADSUP.title}>
      <Lede>{HEADSUP.lede}</Lede>
      <Fig left={HEADSUP.fig} />
      <svg className="spark rv" id="spk" viewBox="0 0 720 190" role="img" aria-label={HEADSUP.svgLabel}>
        <line x1="0" y1="150" x2="720" y2="150" stroke="var(--line)" />
        <path className="base" d="M0 128 L70 122 L140 130 L210 120 L280 126 L350 118 L420 124 L470 122" />
        <path className="sp" d="M470 122 L500 112 L530 28 L560 96 L590 118 L650 122 L720 116" />
        <circle className="pt" cx="530" cy="28" r="5.5" fill="var(--brand)" />
        <text className="lb" x="446" y="16" textAnchor="end">
          {HEADSUP.peak}
        </text>
        {HEADSUP.days.map((d, i) => (
          <text key={d} x={i * 180} y="172">
            {d}
          </text>
        ))}
      </svg>
      <ul className="hu rv">
        {HEADSUP.items.map(([name, red, text]) => (
          <li key={name}>
            <b>
              <span className={red ? "sev r" : "sev"} />
              {name}
            </b>
            <span>{text}</span>
          </li>
        ))}
      </ul>
      <div className="slack rv" role="img" aria-label={HEADSUP.slackLabel}>
        <div className="h">
          <span>{HEADSUP.slackChannel}</span>
          <span>{HEADSUP.slackKind}</span>
        </div>
        <div className="m">
          <div className="av">
            <svg viewBox="0 0 40 40" fill="none" stroke="var(--bg)" strokeWidth="3" strokeLinecap="round" aria-hidden="true">
              <path d="M30 18c-5-6-12-3-9 3 3 6-4 6-3 13" />
              <path d="M30 18l7 1-7 2" />
            </svg>
          </div>
          <div>
            <b>TokenHeron</b> <span className="mono" style={{ fontSize: 11, color: "var(--mute)" }}>{HEADSUP.slackTime}</span>
            <p>
              {HEADSUP.slackBefore}
              <b>{HEADSUP.slackBold}</b>
              {HEADSUP.slackAfter}
            </p>
          </div>
        </div>
      </div>
    </Chapter>
  );
}

