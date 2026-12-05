/** "This is sample data, so nothing is saved here."
 *  Any screen that saves, invites, applies or finishes calls this FIRST and stops when it says yes:
 *
 *    const guard = useDemoGuard();
 *    const onSave = () => { if (guard()) return; save.mutate(); };
 *
 *  In the sample company the message shows and the server is never called. Outside it, guard() does nothing and returns false. */
import { useCallback } from "react";
import { DEMO } from "../copy";
import { usePortal } from "../shell/context";

export const DEMO_BLOCKED_EVENT = "th-demo-blocked";

/** Show the message (the banner's toast host listens for it). */
export function announceBlocked(message: string = DEMO.blocked): void {
  window.dispatchEvent(new CustomEvent(DEMO_BLOCKED_EVENT, { detail: message }));
}

/** Pure form: true when the write must stop. */
export function blockWrite(demo: boolean): boolean {
  if (!demo) return false;
  announceBlocked();
  return true;
}

/** True (and shows the message) when this is the sample company; the caller then returns without calling the server. */
export function useDemoGuard(): () => boolean {
  const { demo } = usePortal();
  return useCallback(() => blockWrite(demo), [demo]);
}
