/** The small shared state and helpers every glow scene uses. No DOM is created here. */
import type { Mode } from "../copy";

export const NS = "http://www.w3.org/2000/svg";
export const RT = 56; // height of the fixed header: the rail and canvases start below it

export const clamp = (v: number, a = 0, b = 1) => (v < a ? a : v > b ? b : v);
export const lerp = (a: number, b: number, t: number) => a + (b - a) * t;
export const eo = (t: number) => 1 - Math.pow(1 - clamp(t), 3);
export const eio = (t: number) => {
  t = clamp(t);
  return t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
};
export const R = (a: number, b: number) => a + Math.random() * (b - a);

/** The three adaptive quality steps: back-canvas scale and particle factor. */
export const SBS = [0.6, 0.45, 0.34];
export const PFS = [1, 0.55, 0.3];

export interface StageArea {
  l: number;
  t: number;
  w: number;
  h: number;
  s: number;
}

export interface Sprites {
  e: HTMLCanvasElement;
  p: HTMLCanvasElement;
  f: HTMLCanvasElement;
}

/** Everything the scenes share. One object, made once per page, changed in place. */
export interface Ctx {
  root: HTMLElement;
  q: <E extends Element = HTMLElement>(sel: string, from?: ParentNode) => E;
  qa: <E extends Element = HTMLElement>(sel: string, from?: ParentNode) => E[];
  cb: HTMLCanvasElement;
  cf: HTMLCanvasElement;
  xb: CanvasRenderingContext2D;
  xf: CanvasRenderingContext2D;
  RM: boolean;
  dark: boolean;
  LK: number;
  T: number;
  Q: number;
  PF: number;
  SB: number;
  DPR: number;
  VW: number;
  VH: number;
  SA: StageArea | null;
  GK: number;
  cp: string; // current pose
  cm: Mode | ""; // current mode
  V: Record<string, boolean>; // which scenes are on screen
  spend: number;
  eyeP: number;
  PROG: number;
  W: number;
  H: number;
  CX: number;
  GY: number;
  SP: Partial<Sprites>;
  sx: (v: number) => number;
  sy: (v: number) => number;
  gcol: () => string;
  gl: (x: CanvasRenderingContext2D, s: HTMLCanvasElement, px: number, py: number, r: number, a: number, k?: number) => void;
  addRipple: () => void;
  /** Scenes that other scenes call into. */
  hooks: { strikeFX?: () => void; coinFX?: () => void };
}

/** One soft glow sprite: a radial gradient drawn once, stamped many times. */
function sprite(rgb: string, core: string): HTMLCanvasElement {
  const s = 64;
  const c = document.createElement("canvas");
  c.width = c.height = s;
  const x = c.getContext("2d");
  if (!x) return c;
  const g = x.createRadialGradient(32, 32, 0, 32, 32, 32);
  g.addColorStop(0, `rgba(${core},1)`);
  g.addColorStop(0.16, `rgba(${rgb},.8)`);
  g.addColorStop(0.45, `rgba(${rgb},.2)`);
  g.addColorStop(1, `rgba(${rgb},0)`);
  x.fillStyle = g;
  x.fillRect(0, 0, s, s);
  return c;
}

export function buildSprites(c: Ctx) {
  c.SP.e = c.dark ? sprite("255,90,46", "255,235,225") : sprite("214,61,18", "214,61,18");
  c.SP.p = c.dark ? sprite("242,239,233", "255,255,255") : sprite("214,61,18", "214,61,18");
  c.SP.f = sprite("255,90,46", "255,226,210");
}

export function makeCtx(root: HTMLElement, cb: HTMLCanvasElement, cf: HTMLCanvasElement, xb: CanvasRenderingContext2D, xf: CanvasRenderingContext2D, RM: boolean, dark: boolean): Ctx {
  const c: Ctx = {
    root,
    q: ((sel: string, from: ParentNode = root) => from.querySelector(sel)) as Ctx["q"],
    qa: ((sel: string, from: ParentNode = root) => Array.from(from.querySelectorAll(sel))) as Ctx["qa"],
    cb, cf, xb, xf, RM, dark,
    LK: dark ? 1 : 0.55,
    T: RM ? 8 : 0,
    Q: 0,
    PF: 1,
    SB: SBS[0],
    DPR: Math.min(window.devicePixelRatio || 1, 2),
    VW: window.innerWidth,
    VH: window.innerHeight,
    SA: null,
    GK: 1,
    cp: "",
    cm: "",
    V: {},
    spend: 0.4,
    eyeP: 0,
    PROG: 0,
    W: 96,
    H: 700,
    CX: 48,
    GY: 260,
    SP: {},
    sx: (v) => (c.SA ? c.SA.l + (v + 70) * c.SA.s : 0),
    sy: (v) => (c.SA ? c.SA.t + v * c.SA.s : 0),
    gcol: () => (c.dark ? "255,90,46" : "214,61,18"),
    gl: (x, s, px, py, r, a, k = c.LK) => {
      x.globalAlpha = clamp(a * k);
      x.drawImage(s, px - r, py - r, r * 2, r * 2);
    },
    addRipple: () => {},
    hooks: {},
  };
  buildSprites(c);
  return c;
}

/** A tiny seeded random, so the sample droplets are the same each visit. */
export function seeded(seed = 7) {
  let s = seed;
  return () => (s = (s * 16807) % 2147483647) / 2147483647;
}
