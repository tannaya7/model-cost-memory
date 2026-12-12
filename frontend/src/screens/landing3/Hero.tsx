/** The opening: the three-line promise, a plain sentence about what TokenHeron does, two ways in, and the ticker of sample calls. */
import type { CSSProperties } from "react";
import { Link } from "react-router-dom";
import { HERO, NAV, TICKER, TICKER_ARIA, TICKER_LABEL } from "./copy";
import { Mini } from "./Heron";
import { ArrowIcon } from "./parts";

/** The calls scroll past in a loop. The second copy is only there to make the loop seamless, so it is hidden from screen readers. */
export function Ticker() {
  const row = (dup: boolean) =>
    TICKER.map(([prov, model, tok, cost], i) => (
      <span key={`${dup ? "d" : "a"}${i}`} className={dup ? "dup" : undefined} aria-hidden={dup ? true : undefined}>
        <i>{prov}</i> <b>{model}</b> {tok} tok <b>${cost}</b>
      </span>
    ));
  return (
    <div className="tick" role="group" aria-label={TICKER_ARIA}>
      <span className="lab">{TICKER_LABEL}</span>
      <div className="track" id="trk">
        {row(false)}
        {row(true)}
      </div>
    </div>
  );
}

export function Cta({ signedIn, style }: { signedIn: boolean; style?: CSSProperties }) {
  return (
    <div className="cta rv d3" style={style}>
      <Link className="btn" to="/demo">
        {HERO.cta} <ArrowIcon />
      </Link>
      {signedIn ? (
        <Link className="tl" to="/projects">
          {NAV.openProjects}
        </Link>
      ) : (
        <Link className="tl" to="/signin">
          {HERO.signIn}
        </Link>
      )}
    </div>
  );
}

/** The promise, one line at a time (each line slides up). */
function HeadlineLines() {
  return (
    <>
      <span className="l">
        <span>{HERO.lines[0]}</span>
      </span>{" "}
      <span className="l">
        <span>{HERO.lines[1]}</span>
      </span>{" "}
      <span className="l">
        <span>
          {HERO.lines[2]}{" "}
          <span className="uw">
            <em>{HERO.underlined}</em>
            <svg viewBox="0 0 300 20" preserveAspectRatio="none" aria-hidden="true">
              <path d="M3 12 C60 4 120 16 180 8 S270 10 297 6" />
            </svg>
          </span>
        </span>
      </span>
    </>
  );
}

export function Hero({ signedIn }: { signedIn: boolean }) {
  return (
    <section className="hero" data-mode="calls" data-pose="stand" aria-labelledby="h0">
      <div>
        <Mini pose="stand" />
        <p className="fig rv">
          <span>{HERO.brand}</span>
          <span>{HERO.kicker}</span>
        </p>
        <h1 id="h0" className="rv"><HeadlineLines /></h1>
        <p className="lede rv d2">
          {HERO.lede} <b>{HERO.ledeBold}</b> {HERO.ledeEnd}
        </p>
        <Cta signedIn={signedIn} />
        <p className="cue">
          <svg viewBox="0 0 14 34" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
            <path d="M7 0v30M1 24l6 8 6-8" />
          </svg>
          {HERO.cue}
        </p>
      </div>
      <Ticker />
    </section>
  );
}
