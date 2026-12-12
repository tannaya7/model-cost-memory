/** Small pieces every chapter shares: the rule on top, the big outlined number, the heading with one slanted word, the figure caption. */
import type { ReactNode } from "react";
import type { Mode } from "./copy";
import { Mini, type PoseName } from "./Heron";

/** One chapter of the story. data-mode / data-pose tell the rail and the heron what to show while it is in the middle of the screen. */
export function Chapter({ n, rule, mode, pose, title, children }: { n: number; rule: string; mode: Mode; pose: PoseName; title: readonly [string, string] | readonly [string, string, string]; children: ReactNode }) {
  const num = String(n).padStart(2, "0");
  return (
    <section className="ch" id={`c${n}`} data-mode={mode} data-pose={pose} aria-labelledby={`h${n}`}>
      <div className="rule rv">
        <span>{rule}</span>
        <span>Fig. {n}</span>
      </div>
      <Mini pose={pose} />
      {n < 7 && (
        <span className="num rv" aria-hidden="true">
          {num}
        </span>
      )}
      <Heading id={`h${n}`} parts={title} />
      {children}
    </section>
  );
}

/** A heading whose middle (or last) part leans: parts are [before, leaning, after?]. */
export function Heading({ id, parts }: { id: string; parts: readonly string[] }) {
  return (
    <h2 id={id} className="rv">
      {parts[0]}
      <em>{parts[1]}</em>
      {parts[2] ?? ""}
    </h2>
  );
}

export function Fig({ left, right = "Sample" }: { left: string; right?: string }) {
  return (
    <p className="fig rv">
      <span>{left}</span>
      <span>{right}</span>
    </p>
  );
}

export function Lede({ children, delay = "d1" }: { children: ReactNode; delay?: "d1" | "d2" | "d3" }) {
  return <p className={`lede rv ${delay}`}>{children}</p>;
}

export function ArrowIcon() {
  return (
    <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="2.4" aria-hidden="true">
      <path d="M3 10h13M11 4l6 6-6 6" />
    </svg>
  );
}
