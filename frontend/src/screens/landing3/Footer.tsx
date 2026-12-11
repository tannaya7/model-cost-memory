/** The foot of the page: the legal links, sign in, and the switch for animations. */
import { Link } from "react-router-dom";
import { projectPath } from "../../shared/projectPath";
import { useMotion } from "../../shared/motion/useMotion";
import { FOOT } from "./copy";

export function Footer({ signedIn, demoProject }: { signedIn: boolean; demoProject: boolean }) {
  const { calm, set } = useMotion();
  return (
    <footer>
      <span className="logo" style={{ fontSize: 18 }}>
        TokenHeron
      </span>
      <span className="sp" />
      <Link to="/privacy">{FOOT.privacy}</Link>
      <Link to="/terms">{FOOT.terms}</Link>
      {!signedIn && <Link to="/signin">{FOOT.signIn}</Link>}
      {demoProject && <Link to={projectPath("demo")}>{FOOT.liveDemo}</Link>}
      <button type="button" className="tl footbtn" aria-pressed={calm} onClick={() => set(calm ? "full" : "calm")}>
        {calm ? FOOT.animOff : FOOT.animOn}
      </button>
      <small>{FOOT.small}</small>
    </footer>
  );
}
