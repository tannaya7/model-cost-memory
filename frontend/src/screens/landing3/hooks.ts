/** Hooks the landing page uses: things fade in as they scroll into view, and the glow engine lives and dies with the page. */
import { useEffect, type RefObject } from "react";
import type { ViewKey } from "./copy";
import { createGlow, type GlowEngine } from "./glow/engine";

/** Every element with class "rv" fades up once, the first time it is mostly in view. It then tells the engine ("shown") so a scene can start.
 *  With calm motion everything is simply shown. */
export function useReveal(root: RefObject<HTMLElement | null>, calm: boolean) {
  useEffect(() => {
    const el = root.current;
    if (!el) return;
    const items = Array.from(el.querySelectorAll<HTMLElement>(".rv"));
    el.querySelector("#h0")?.classList.add("in");
    if (calm || typeof IntersectionObserver === "undefined") {
      items.forEach((e) => e.classList.add("in"));
      return;
    }
    const io = new IntersectionObserver(
      (entries) =>
        entries.forEach((e) => {
          if (!e.isIntersecting) return;
          const t = e.target as HTMLElement;
          t.classList.add("in");
          io.unobserve(t);
          t.dispatchEvent(new Event("shown"));
        }),
      { threshold: 0.18, rootMargin: "0px 0px -6% 0px" },
    );
    items.forEach((e) => io.observe(e));
    return () => io.disconnect();
  }, [root, calm]);
}

/** Starts the glow layer when the page is on screen and stops it, with every listener, when it leaves.
 *  Returns a function to tell it who is looking in the company tree. */
export function useGlow(root: RefObject<HTMLElement | null>, calm: boolean, dark: boolean, engineRef: RefObject<GlowEngine | null> & { current: GlowEngine | null }) {
  useEffect(() => {
    const el = root.current;
    if (!el) return;
    const eng = createGlow(el, { reduced: calm, dark });
    engineRef.current = eng;
    eng?.start();
    return () => {
      eng?.destroy();
      engineRef.current = null;
    };
    // The engine is rebuilt only when calm motion changes (the page remounts); the theme is passed on below.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [root, calm]);

  useEffect(() => {
    engineRef.current?.setDark(dark);
  }, [dark, engineRef]);
}

export function useTreeView(engineRef: { current: GlowEngine | null }, view: ViewKey) {
  useEffect(() => {
    engineRef.current?.setTreeView(view);
  }, [engineRef, view]);
}
