import { useEffect, useRef, useState } from "react";
import { DEMO_BLOCKED_EVENT } from "./demoGuard";

const LIFETIME_MS = 6000;

/** Shows the "nothing is saved" message when any screen announces it. It lives in the banner, so it needs nothing else around it. */
export function BlockedToast() {
  const [message, setMessage] = useState<string | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  useEffect(() => {
    const on = (e: Event) => {
      setMessage(String((e as CustomEvent).detail ?? ""));
      clearTimeout(timer.current);
      timer.current = setTimeout(() => setMessage(null), LIFETIME_MS);
    };
    window.addEventListener(DEMO_BLOCKED_EVENT, on);
    return () => {
      window.removeEventListener(DEMO_BLOCKED_EVENT, on);
      clearTimeout(timer.current);
    };
  }, []);
  if (!message) return null;
  return (
    <div className="pointer-events-none fixed inset-x-0 bottom-20 z-[90] flex justify-center px-4 md:bottom-6 md:justify-end md:px-6">
      <div role="status" data-testid="blocked-toast" className="pointer-events-auto flex w-full max-w-sm items-center gap-2.5 rounded-[12px] border border-accent-2/60 bg-surface px-3.5 py-2.5 text-sm text-ink shadow-lg">
        <span className="min-w-0 flex-1 [overflow-wrap:anywhere]">{message}</span>
        <button type="button" aria-label="Close message" onClick={() => setMessage(null)} className="grid h-8 w-8 place-items-center rounded-md text-dim hover:text-ink focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent">
          <span aria-hidden>×</span>
        </button>
      </div>
    </div>
  );
}
