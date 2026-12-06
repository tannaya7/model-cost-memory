import { useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import { HINTS, STATES, type HintKey } from "../copy";

const OPEN_EVENT = "portal-explain-open";

/**
 * The small "what does this mean?" hint that sits next to every number, chart, pill and button.
 * It opens on hover, on keyboard focus and on a tap or click, and closes with Escape or a click elsewhere.
 * The text comes from the hint dictionary in copy.ts (pass `id`), so the same words appear everywhere.
 * `about` names the thing the hint is for, so a screen reader hears "What does this mean? We spent".
 */
export function Explain({ id, about, text }: { id: HintKey; about: string; text?: string }) {
  const [pinned, setPinned] = useState(false);
  const [hover, setHover] = useState(false);
  const [focus, setFocus] = useState(false);
  const [shift, setShift] = useState(0);
  const root = useRef<HTMLSpanElement>(null);
  const bubble = useRef<HTMLSpanElement>(null);
  const uid = useId();
  const body = text ?? HINTS[id];
  const open = pinned || hover || focus;

  useEffect(() => {
    if (!open) return;
    const onDown = (e: Event) => {
      if (root.current && !root.current.contains(e.target as Node)) {
        setPinned(false);
        setHover(false);
        setFocus(false);
      }
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setPinned(false);
        setHover(false);
        setFocus(false);
      }
    };
    const onOther = (e: Event) => {
      if ((e as CustomEvent).detail !== uid) setPinned(false);
    };
    document.addEventListener("mousedown", onDown);
    document.addEventListener("touchstart", onDown);
    document.addEventListener("keydown", onKey);
    window.addEventListener(OPEN_EVENT, onOther);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("touchstart", onDown);
      document.removeEventListener("keydown", onKey);
      window.removeEventListener(OPEN_EVENT, onOther);
    };
  }, [open, uid]);

  // Keep the bubble on the screen: slide it sideways when it would run off an edge.
  useLayoutEffect(() => {
    if (!open || !bubble.current) {
      setShift(0);
      return;
    }
    const r = bubble.current.getBoundingClientRect();
    const margin = 8;
    const right = r.right - (window.innerWidth - margin);
    const left = margin - r.left;
    setShift(right > 0 ? -right : left > 0 ? left : 0);
  }, [open]);

  return (
    <span
      ref={root}
      data-explain={id}
      className="relative inline-flex align-middle"
      onMouseEnter={() => setHover(true)}
      onMouseLeave={() => setHover(false)}
    >
      <button
        type="button"
        aria-label={`${STATES.explainLabel} ${about}`}
        aria-expanded={open}
        aria-describedby={open ? uid : undefined}
        onFocus={() => setFocus(true)}
        onBlur={() => setFocus(false)}
        onClick={() => {
          if (!pinned) window.dispatchEvent(new CustomEvent(OPEN_EVENT, { detail: uid }));
          setPinned((p) => !p);
        }}
        className="grid h-6 w-6 place-items-center rounded-full border border-rule bg-surface-2 text-[11px] font-semibold leading-none text-dim transition hover:border-accent hover:text-accent focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
      >
        ?
      </button>
      {open && (
        <span
          ref={bubble}
          id={uid}
          role="tooltip"
          style={{ transform: `translateX(${shift}px)` }}
          className="absolute left-0 top-full z-30 mt-2 w-64 max-w-[calc(100vw-1rem)] rounded-[12px] border border-rule bg-surface p-3 text-left text-[13px] font-normal normal-case leading-relaxed tracking-normal text-ink shadow-xl"
        >
          {body}
        </span>
      )}
    </span>
  );
}
