/** The glow engine: two canvases of additive light on top of the page, with a frame loop that starts, stops and cleans up.
 *  It only reads the page (positions of things) and paints; the words and layout come from React.
 *  Adaptive quality: if frames run slow it paints fewer particles on a smaller back canvas.
 *  It pauses when the tab is hidden or the page is scrolled out of view, and releases every listener on destroy. */
import type { ViewKey } from "../copy";
import { clamp, lerp, makeCtx, buildSprites, PFS, SBS, type Ctx } from "./ctx";
import { createFront } from "./front";
import { createGather } from "./gather";
import { createLedger } from "./ledger";
import { createPlan } from "./plan";
import { createRail } from "./rail";
import { createSpark } from "./spark";
import { createStage } from "./stage";
import { createTree } from "./tree";

export interface GlowEngine {
  setDark: (dark: boolean) => void;
  setTreeView: (k: ViewKey) => void;
  start: () => void;
  stop: () => void;
  destroy: () => void;
  /** Where the engine is, for tests and the adaptive-quality check. */
  info: () => { running: boolean; quality: number; frame: number };
}

export function createGlow(root: HTMLElement, opts: { reduced: boolean; dark: boolean }): GlowEngine | null {
  const cb = root.querySelector<HTMLCanvasElement>("#fxb");
  const cf = root.querySelector<HTMLCanvasElement>("#fxf");
  // No drawing support (an old or stripped-down browser, or the test environment): the page works without the glow.
  if (!cb || !cf || typeof CanvasRenderingContext2D === "undefined") return null;
  let xb: CanvasRenderingContext2D | null = null;
  let xf: CanvasRenderingContext2D | null = null;
  try {
    xb = cb.getContext("2d");
    xf = cf.getContext("2d");
  } catch {
    return null;
  }
  if (!xb || !xf) return null;

  const c: Ctx = makeCtx(root, cb, cf, xb, xf, opts.reduced, opts.dark);
  const rail = createRail(c);
  const stage = createStage(c, (m) => rail.setCaption(m));
  const gather = createGather(c);
  const spark = createSpark(c);
  const plan = createPlan(c);
  const tree = createTree(c);
  const ledger = createLedger(c);
  const front = createFront(c);

  const vis = (el: Element | null) => {
    if (!el) return false;
    const r = el.getBoundingClientRect();
    return r.bottom > 56 && r.top < c.VH;
  };
  const gsc = c.q("#gsc");
  const spk = c.q("#spk");
  const planEl = c.q("#plan");
  const trEl = c.q("#tr");
  const ledEl = c.q("#led");
  const tbw = c.q("#tbw");
  function refreshV() {
    c.V = { g: vis(gsc), s: vis(spk), p: vis(planEl), t: vis(trEl), l: vis(ledEl), tb: vis(tbw) };
  }

  function sizeC() {
    c.VW = window.innerWidth;
    c.VH = window.innerHeight;
    cb!.width = Math.max(2, (c.VW * c.SB) | 0);
    cb!.height = Math.max(2, (c.VH * c.SB) | 0);
    cf!.width = (c.VW * c.DPR) | 0;
    cf!.height = (c.VH * c.DPR) | 0;
  }
  function geo() {
    rail.geo();
    sizeC();
    stage.geo();
    rail.place();
  }

  let sly = window.scrollY;
  let sv = 0;
  let fc = 0;
  function render(dt: number) {
    c.T += dt;
    if (c.RM) c.T = 8;
    if (fc++ % 6 === 0) refreshV();
    const y = window.scrollY;
    sv = sv * 0.9 + Math.abs(y - sly) * 0.1;
    sly = y;
    c.spend = Math.max(0, c.spend - dt * 0.1);
    const mkk = c.cm === "savings" ? 0.7 : c.cm === "calls" ? 1 : 0.9;
    const br = 0.5 + 0.5 * Math.sin(c.T * 0.8);
    const sn = clamp(c.spend);
    c.GK = lerp(c.GK, (0.7 + 0.3 * sn) * (1 + 0.18 * br * (0.4 + sn)) * mkk, 0.05);
    const x = xb!;
    x.setTransform(c.SB, 0, 0, c.SB, 0, 0);
    x.globalCompositeOperation = "source-over";
    x.globalAlpha = 1;
    x.clearRect(0, 0, c.VW, c.VH);
    x.globalCompositeOperation = c.dark ? "lighter" : "source-over";
    if (!c.RM) rail.step(dt, sv);
    stage.ambient();
    stage.ripples(dt);
    rail.draw();
    rail.tagsUpd(dt);
    stage.stageUpd(dt);
    gather.draw(dt);
    spark.draw();
    plan.draw(dt);
    tree.draw(c.T);
    ledger.draw(dt);
    x.globalAlpha = 1;
    if (!c.RM) front.draw(dt);
  }

  // adaptive quality: measure frame time and step down
  let last = performance.now();
  let fa = 0.0167;
  let nf = 0;
  let lastDeg = 0;
  let raf = 0;
  let running = false;
  let visibleOnPage = true;
  const setQ = (n: number) => {
    c.Q = n;
    c.PF = PFS[n];
    c.SB = SBS[n];
    root.classList.toggle("lq", n >= 1);
    root.dataset.quality = String(n);
    sizeC();
  };
  const loop = (now: number) => {
    raf = requestAnimationFrame(loop);
    const dt = (now - last) / 1000;
    last = now;
    if (dt <= 0) return;
    if (dt < 0.1) {
      nf++;
      fa = nf < 5 ? dt : lerp(fa, dt, 0.04);
      if (nf > 50 && fa > 0.024 && c.Q < 2 && now - lastDeg > 2500) {
        lastDeg = now;
        setQ(c.Q + 1);
      }
    }
    render(Math.min(0.05, dt));
  };
  const reflect = () => {
    root.dataset.glow = running ? "running" : "paused";
  };
  function start() {
    if (c.RM || running || document.hidden || !visibleOnPage) return;
    running = true;
    last = performance.now();
    raf = requestAnimationFrame(loop);
    reflect();
  }
  function stop() {
    running = false;
    cancelAnimationFrame(raf);
    reflect();
  }
  const stillFrame = () => {
    if (c.RM) requestAnimationFrame(() => render(0));
  };

  const onVisibility = () => {
    if (c.RM) return;
    if (document.hidden) stop();
    else start();
  };
  const onResize = () => {
    geo();
    stage.upd();
    stillFrame();
  };
  let tk = false;
  const onScroll = () => {
    if (tk) return;
    tk = true;
    requestAnimationFrame(() => {
      tk = false;
      stage.upd();
      stillFrame();
    });
  };
  document.addEventListener("visibilitychange", onVisibility);
  window.addEventListener("resize", onResize);
  window.addEventListener("scroll", onScroll, { passive: true });
  let io: IntersectionObserver | null = null;
  if (typeof IntersectionObserver !== "undefined") {
    io = new IntersectionObserver((es) => {
      visibleOnPage = es.some((e) => e.isIntersecting);
      if (c.RM) return;
      if (visibleOnPage) start();
      else stop();
    });
    io.observe(root);
  }

  geo();
  stage.upd();
  refreshV();
  setQ(0);
  if (c.RM) render(0);

  return {
    setDark(d) {
      c.dark = d;
      c.LK = d ? 1 : 0.55;
      buildSprites(c);
      stillFrame();
    },
    setTreeView: (k) => {
      tree.setView(k);
      stillFrame();
    },
    start,
    stop,
    destroy() {
      stop();
      document.removeEventListener("visibilitychange", onVisibility);
      window.removeEventListener("resize", onResize);
      window.removeEventListener("scroll", onScroll);
      io?.disconnect();
      rail.dispose();
      stage.dispose();
      gather.dispose();
      spark.dispose();
      tree.dispose();
      ledger.dispose();
      front.dispose();
      xb!.clearRect(0, 0, cb.width, cb.height);
      xf!.setTransform(1, 0, 0, 1, 0, 0);
      xf!.clearRect(0, 0, cf.width, cf.height);
      root.classList.remove("lq");
    },
    info: () => ({ running, quality: c.Q, frame: fc }),
  };
}
