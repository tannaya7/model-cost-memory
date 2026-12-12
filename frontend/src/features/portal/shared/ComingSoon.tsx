import { usePortal } from "../shell/context";
import type { SubtitleKey } from "../copy";
import { STATES } from "../copy";
import { EmptyPanel } from "./StatePanels";
import { ScreenHeader } from "./ScreenHeader";

/** The body of a screen that a later step fills in. It says so in plain words and offers a way back. */
export function ComingSoon({ screen }: { screen: SubtitleKey }) {
  const { base } = usePortal();
  return (
    <div className="flex flex-col gap-5" data-stub={screen}>
      <ScreenHeader screen={screen} />
      <EmptyPanel title={STATES.comingTitle} why={STATES.comingWhy} next={STATES.comingNext} to={base ? `${base}/home` : "/"} />
    </div>
  );
}
