import { useState } from "react";
import { Link } from "react-router-dom";
import { DEMO } from "../copy";
import { Explain } from "../shared/Explain";
import { BlockedToast } from "./BlockedToast";
import { DemoTour, TOUR_RESTART_EVENT } from "./DemoTour";
import { forgetTourDone } from "./tour";
import { PersonaSwitcher } from "./PersonaSwitcher";

const linkCls = "rounded text-[13px] font-semibold text-[#8fe0f5] underline-offset-2 hover:underline focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4fd0ee]";
const hintCls = "[&_button]:border-white/40 [&_button]:bg-transparent [&_button]:text-white";

/** What the SAMPLE DATA banner adds in the sample company: who you are viewing as, a short explainer,
 *  the way back to the first page, the tour and the "nothing is saved" message. */
export function DemoBannerTools() {
  const [more, setMore] = useState(false);
  return (
    <>
      <div className="flex w-full flex-wrap items-center gap-x-4 gap-y-2" data-testid="demo-tools">
        <PersonaSwitcher />
        <button type="button" aria-expanded={more} aria-controls="demo-what-is" onClick={() => setMore((m) => !m)} className={linkCls}>
          {more ? DEMO.whatIsClose : DEMO.whatIsButton}
        </button>
        <span className={hintCls}><Explain id="demo.whatIs" about={DEMO.whatIsButton} /></span>
        <Link to="/demo" className={linkCls}>{DEMO.backToStart}</Link>
        <span className={hintCls}><Explain id="demo.back" about={DEMO.backToStart} /></span>
        <button type="button" onClick={() => { forgetTourDone(); window.dispatchEvent(new Event(TOUR_RESTART_EVENT)); }} className={linkCls}>{DEMO.tourAgain}</button>
        <Link to="/signin" className={linkCls}>{DEMO.startMine}</Link>
        <span className={hintCls}><Explain id="demo.mine" about={DEMO.startMine} /></span>
      </div>
      {more && <p id="demo-what-is" className="w-full text-[13px] text-white/85">{DEMO.whatIs}</p>}
    </>
  );
}

/** The tour card and the message: placed outside the strip so the strip stays a short status line. */
export function DemoOverlays() {
  return (
    <>
      <DemoTour />
      <BlockedToast />
    </>
  );
}
