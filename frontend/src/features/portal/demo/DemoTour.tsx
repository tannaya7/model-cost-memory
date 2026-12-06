import { useEffect, useMemo, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { DEMO } from "../copy";
import { Explain } from "../shared/Explain";
import { usePortal } from "../shell/context";
import { rememberTourDone, tourDone, tourSteps } from "./tour";

export const TOUR_RESTART_EVENT = "th-demo-tour-restart";

/** The short guided tour: a small card that never blocks the page. It shows once, can be skipped at any step
 *  (button or Escape), and the browser remembers that it was seen. */
export function DemoTour() {
  const { role, base } = usePortal();
  const navigate = useNavigate();
  const { search } = useLocation();
  const steps = useMemo(() => tourSteps(role, base), [role, base]);
  const [open, setOpen] = useState(() => !tourDone());
  const [at, setAt] = useState(0);
  const finish = () => { rememberTourDone(); setOpen(false); };

  useEffect(() => {
    const again = () => { setAt(0); setOpen(true); };
    window.addEventListener(TOUR_RESTART_EVENT, again);
    return () => window.removeEventListener(TOUR_RESTART_EVENT, again);
  }, []);
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") finish(); };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  });

  if (!open || steps.length === 0) return null;
  const i = Math.min(at, steps.length - 1);
  const step = steps[i];
  const last = i === steps.length - 1;
  const go = (n: number) => {
    setAt(n);
    const to = steps[n]?.to;
    if (to) navigate(`${to}${search}`);
  };
  return (
    <section aria-label={DEMO.tourLabel} data-testid="demo-tour" className="fixed inset-x-3 bottom-20 z-[80] max-w-sm rounded-[14px] border border-accent/50 bg-surface p-4 text-ink shadow-2xl md:inset-x-auto md:bottom-6 md:left-72">
      <div className="flex items-center justify-between gap-2">
        <p className="text-xs font-semibold uppercase tracking-wide text-dim">{DEMO.tourStep(i + 1, steps.length)}</p>
        <Explain id="demo.tour" about={DEMO.tourLabel} />
      </div>
      <h2 className="mt-1 text-base font-semibold">{step.title}</h2>
      <p className="mt-1 text-sm text-dim">{step.text}</p>
      <div className="mt-3 flex flex-wrap items-center gap-2">
        {i > 0 && <button type="button" onClick={() => go(i - 1)} className="min-h-9 rounded-md border border-rule px-3 text-sm font-semibold focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent">{DEMO.tourBack}</button>}
        {last ? (
          <button type="button" onClick={finish} className="min-h-9 rounded-md bg-accent px-3 text-sm font-semibold text-white focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent">{DEMO.tourDone}</button>
        ) : (
          <button type="button" onClick={() => go(i + 1)} className="min-h-9 rounded-md bg-accent px-3 text-sm font-semibold text-white focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent">{DEMO.tourNext}</button>
        )}
        <button type="button" onClick={finish} className="min-h-9 rounded-md px-2 text-sm font-semibold text-dim underline-offset-2 hover:underline focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent">{DEMO.tourSkip}</button>
      </div>
    </section>
  );
}
