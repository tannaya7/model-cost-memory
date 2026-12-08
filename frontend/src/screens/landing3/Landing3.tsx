/** The landing page: a river of light down the left, a heron at the side, seven short stops, and one honest list at the end.
 *  The look is scoped to this page only (the .th3 class); the light/dark switch is the app's own. */
import { useRef } from "react";
import { useAuthConfig, useMe } from "../../features/auth/hooks/useAuth";
import { useMotion } from "../../shared/motion/useMotion";
import { useTheme } from "../../shared/theme/theme";
import { Connect } from "./chapters/Connect";
import { Company } from "./chapters/Company";
import { Gather } from "./chapters/Gather";
import { HeadsUp } from "./chapters/HeadsUp";
import { Ledger } from "./chapters/Ledger";
import { Plan } from "./chapters/Plan";
import { Watch } from "./chapters/Watch";
import { GlowCanvases, Header, Rail } from "./Chrome";
import { NAV } from "./copy";
import { Footer } from "./Footer";
import type { GlowEngine } from "./glow/engine";
import { HeronDefs, HeronStage } from "./Heron";
import { Hero } from "./Hero";
import { useGlow, useReveal } from "./hooks";
import "./landing3.css";

function Page({ calm, signedIn, demoProject }: { calm: boolean; signedIn: boolean; demoProject: boolean }) {
  const root = useRef<HTMLDivElement>(null);
  const engine = useRef<GlowEngine | null>(null);
  const [theme] = useTheme();
  useReveal(root, calm);
  useGlow(root, calm, theme === "dark", engine);
  return (
    <div className={calm ? "th3 rm" : "th3"} ref={root} data-landing="v3">
      <a className="skip" href="#c1">
        {NAV.skip}
      </a>
      <GlowCanvases />
      <HeronDefs />
      <Header signedIn={signedIn} />
      <Rail />
      <div id="tip" role="status" />
      <HeronStage />
      <main id="top">
        <div className="wrap">
          <Hero signedIn={signedIn} />
          <Connect calm={calm} />
          <Gather />
          <Watch />
          <HeadsUp />
          <Plan calm={calm} />
          <Company engine={engine} />
          <Ledger signedIn={signedIn} />
          <Footer signedIn={signedIn} demoProject={demoProject} />
        </div>
      </main>
    </div>
  );
}

export default function Landing3() {
  const me = useMe();
  const config = useAuthConfig();
  const { calm } = useMotion();
  // The page is rebuilt when calm motion is switched, so the still and moving versions never mix.
  return <Page key={calm ? "calm" : "full"} calm={calm} signedIn={Boolean(me.data)} demoProject={Boolean(config.data?.demo_project_id)} />;
}
