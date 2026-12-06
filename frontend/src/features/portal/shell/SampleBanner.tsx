import { SHARED } from "../copy";
import { Explain } from "../shared/Explain";
import { DemoBannerTools, DemoOverlays } from "../demo/DemoBannerTools";

/** The permanent strip in the sample company. It sits above every page and cannot be closed. */
export function SampleBanner() {
  return (
    <>
    <div role="status" className="flex flex-wrap items-center gap-x-3 gap-y-1 border-b border-accent-2/40 bg-[#07102b] px-4 py-2 text-sm text-white" data-testid="sample-banner">
      <strong className="rounded bg-accent-2 px-2 py-0.5 text-[11px] font-bold tracking-[0.14em] text-white">{SHARED.sampleBanner}</strong>
      <span className="min-w-0 text-[13px] text-white/85">{SHARED.sampleBannerText}</span>
      <span className="[&_button]:border-white/40 [&_button]:bg-transparent [&_button]:text-white"><Explain id="demo.banner" about={SHARED.sampleBanner} /></span>
      <DemoBannerTools />
    </div>
    <DemoOverlays />
    </>
  );
}
