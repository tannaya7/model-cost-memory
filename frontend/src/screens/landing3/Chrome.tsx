/** The parts of the page that stay put while you scroll: the top bar, the river rail with its scan line, and the two glow canvases. */
import { Link } from "react-router-dom";
import { CAPS, NAV, RAIL, THEME_LABEL } from "./copy";
import { useTheme } from "../../shared/theme/theme";
import { SignOutConfirm } from "../../ui/SignOutConfirm";

function Lock() {
  return (
    <svg viewBox="0 0 12 12" aria-hidden="true">
      <rect x="1.5" y="5.5" width="9" height="6" rx="1" />
      <path d="M3.5 5.5V3.5a2.5 2.5 0 015 0v2" />
    </svg>
  );
}
export function Seal({ text }: { text: string }) {
  return (
    <>
      <Lock />
      {text}
    </>
  );
}

/** The mark: a heron's head over water. */
export function Logo({ size }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 40 40" fill="none" stroke="currentColor" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M30 18c-5-6-12-3-9 3 3 6-4 6-3 13" />
      <path d="M30 18l7 1-7 2" />
      <path d="M8 36h24" />
      <circle cx="29" cy="17" r="1.4" fill="var(--brand)" stroke="none" />
    </svg>
  );
}

/** Light or dark. It uses the app's own switch (same saved choice as every other page). */
function ThemeButton() {
  const [theme, setTheme] = useTheme();
  const dark = theme === "dark";
  return (
    <button className="tg" id="tg" type="button" aria-pressed={dark} aria-label={THEME_LABEL} onClick={() => setTheme(dark ? "light" : "dark")}>
      <i aria-hidden="true" />
      <span>{dark ? "Light" : "Dark"}</span>
    </button>
  );
}

export function Header({ signedIn, onSignedOut }: { signedIn: boolean; onSignedOut: () => void }) {
  return (
    <header className="top">
      <a className="logo" href="#top" aria-label={NAV.home}>
        <Logo />
        TokenHeron
      </a>
      <nav className="nav" aria-label="Main">
        <Link className="hide" to="/demo">
          {NAV.sample}
        </Link>
        {signedIn ? (
          <>
            <Link to="/projects">
              <span className="wide">Open your </span>
              <span className="what">projects</span>
            </Link>
            <span className="so">
              <SignOutConfirm triggerClassName="so-btn" onSignedOut={onSignedOut} />
            </span>
          </>
        ) : (
          <Link to="/signin">{NAV.signIn}</Link>
        )}
        <ThemeButton />
      </nav>
    </header>
  );
}

/** The river down the left edge. Each coin is one AI call; the engine moves them and reads them at the scan line. */
export function Rail() {
  return (
    <div id="rail" aria-hidden="true">
      <svg id="rsv" aria-hidden="true" focusable="false">
        <g id="riv" />
        <g id="drops" />
      </svg>
      <div id="gz" />
      <div id="scan" />
      <div id="seal">
        <Seal text={RAIL.sealed} />
      </div>
      <div id="tags">
        <div className="tg2" />
        <div className="tg2" />
        <div className="tg2" />
      </div>
      <div id="cap">{CAPS.calls}</div>
    </div>
  );
}

export function GlowCanvases() {
  return (
    <>
      <canvas id="fxb" aria-hidden="true" />
      <canvas id="fxf" aria-hidden="true" />
    </>
  );
}
