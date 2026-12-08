/** The front canvas: the heron's strike, shock rings, the coin that flies to the saving, rising embers. */
import { clamp, eio, eo, lerp, R, RT, type Ctx } from "./ctx";

interface Particle {
  x: number;
  y: number;
  vx: number;
  vy: number;
  g: number;
  t: number;
  l: number;
  s: number;
  w?: number;
}
interface Coin {
  x0: number;
  y0: number;
  t: number;
  dur: number;
  h: number[];
  big: HTMLElement;
  tr: DOMRect;
}

export function createFront(c: Ctx) {
  const stage = c.q("#stage");
  const p: Particle[] = [];
  const rg: Array<{ x: number; y: number; t: number; dur: number; max: number; ry: number; lw: number }> = [];
  const bm: Array<{ x0: number; y0: number; x1: number; y1: number; t: number }> = [];
  const ev: Array<{ t: number; fn: () => void }> = [];
  const timers: number[] = [];
  let coin: Coin | null = null;
  let until = 0;
  let acc = 0;
  let was = false;
  let rect: HTMLElement | null = null;
  let lastS = -9;

  const bigEl = () => c.root.querySelector<HTMLElement>(".strike .big");
  const rangeRect = (el: HTMLElement) => {
    const r = document.createRange();
    r.selectNodeContents(el);
    return r.getBoundingClientRect();
  };

  function anchorStrike() {
    if (c.SA) return { bx: c.sx(8), by: c.sy(349), tx: c.sx(-38), ty: c.sy(395), wx: c.sx(-34), wy: c.sy(384), sc: c.SA.s };
    const r = c.q("#stk").getBoundingClientRect();
    return { bx: r.left + 30, by: r.top - 70, tx: r.left + 30, ty: r.top, wx: r.left + 30, wy: r.top, sc: 0.8 };
  }
  function burst(x: number, y: number, n: number, sc: number) {
    n = Math.round(n * c.PF);
    for (let i = 0; i < n; i++) {
      const a = -Math.PI / 2 + R(-1.2, 1.2);
      const v = R(70, 300) * sc;
      p.push({ x, y, vx: Math.cos(a) * v, vy: Math.sin(a) * v, g: 380 * sc, t: 0, l: R(0.5, 1.2), s: R(6, 13) * sc });
    }
  }
  function strikeFX() {
    if (lastS > c.T - 2.5) return;
    lastS = c.T;
    const a = anchorStrike();
    c.eyeP = 1;
    bm.push({ x0: a.bx, y0: a.by, x1: a.tx, y1: a.ty, t: c.T });
    ev.push({
      t: c.T + 0.2,
      fn: () => {
        burst(a.wx, a.wy, 46, a.sc * 1.4);
        [0, 0.14, 0.3].forEach((d, i) => rg.push({ x: a.wx, y: a.wy, t: c.T + d, dur: 1.15, max: 170 * a.sc * 1.4, ry: 0.26, lw: 2.6 - i * 0.5 }));
      },
    });
  }
  function coinFX() {
    const big = bigEl();
    if (!big || !c.SA) return;
    const tr = rangeRect(big);
    if (tr.bottom < RT + 10 || tr.top > c.VH) return;
    stage.style.setProperty("--coin", "0");
    timers.push(window.setTimeout(() => stage.style.setProperty("--coin", "1"), 3400));
    coin = { x0: c.sx(36), y0: c.sy(61), t: c.T, dur: 1.15, h: [], big, tr };
  }
  c.hooks.strikeFX = strikeFX;
  c.hooks.coinFX = coinFX;

  function draw(dt: number) {
    const x = c.xf;
    const cf = c.cf;
    const act = p.length || rg.length || bm.length || ev.length || coin || c.T < until;
    if (!act) {
      if (was) {
        x.setTransform(1, 0, 0, 1, 0, 0);
        x.clearRect(0, 0, cf.width, cf.height);
        was = false;
      }
      return;
    }
    was = true;
    x.setTransform(1, 0, 0, 1, 0, 0);
    x.clearRect(0, 0, cf.width, cf.height);
    x.setTransform(c.DPR, 0, 0, c.DPR, 0, 0);
    x.globalCompositeOperation = "source-over";
    for (let i = ev.length - 1; i >= 0; i--)
      if (c.T >= ev[i].t) {
        ev[i].fn();
        ev.splice(i, 1);
      }
    x.lineCap = "round";
    for (let i = bm.length - 1; i >= 0; i--) {
      const b = bm[i];
      const k = c.T - b.t;
      if (k > 1) {
        bm.splice(i, 1);
        continue;
      }
      const pp = eo(k / 0.18);
      const fd = 1 - clamp((k - 0.2) / 0.8);
      const px = b.x0 + (b.x1 - b.x0) * pp;
      const py = b.y0 + (b.y1 - b.y0) * pp;
      for (const [w, a, col] of [[11, 0.14, "255,90,46"], [5, 0.4, "255,110,70"], [2, 1, "255,238,228"]] as Array<[number, number, string]>) {
        x.strokeStyle = `rgba(${col},${a * fd})`;
        x.lineWidth = w * (0.5 + 0.5 * fd);
        x.beginPath();
        x.moveTo(b.x0, b.y0);
        x.lineTo(px, py);
        x.stroke();
      }
    }
    for (let i = rg.length - 1; i >= 0; i--) {
      const g = rg[i];
      const k = (c.T - g.t) / g.dur;
      if (k >= 1) {
        rg.splice(i, 1);
        continue;
      }
      if (k < 0) continue;
      const r = g.max * eo(k);
      x.strokeStyle = `rgba(255,${(100 + 80 * k) | 0},${(60 + 60 * k) | 0},${Math.pow(1 - k, 1.5) * 0.9})`;
      x.lineWidth = g.lw * (1 - k * 0.6);
      x.beginPath();
      x.ellipse(g.x, g.y, r, r * g.ry, 0, 0, 6.283);
      x.stroke();
    }
    const SPf = c.SP.f as HTMLCanvasElement;
    if (coin) {
      const cn = coin;
      const k = (c.T - cn.t) / cn.dur;
      const tr = cn.big.isConnected ? rangeRect(cn.big) : cn.tr;
      const x1 = tr.left + tr.width * 0.5;
      const y1 = tr.top + tr.height * 0.55;
      const pp = eio(k);
      const cx = (cn.x0 + x1) / 2;
      const cy = Math.min(cn.y0, y1) - 110;
      const px = (1 - pp) * (1 - pp) * cn.x0 + 2 * (1 - pp) * pp * cx + pp * pp * x1;
      const py = (1 - pp) * (1 - pp) * cn.y0 + 2 * (1 - pp) * pp * cy + pp * pp * y1;
      cn.h.push(px, py);
      if (cn.h.length > 20) cn.h.splice(0, 2);
      const rr = lerp(11, 6, pp);
      for (let q = cn.h.length - 2; q >= 0; q -= 2) {
        const f = q / cn.h.length;
        x.globalAlpha = f * 0.5;
        x.drawImage(SPf, cn.h[q] - rr * 2 * f, cn.h[q + 1] - rr * 2 * f, rr * 4 * f, rr * 4 * f);
      }
      x.globalAlpha = 1;
      x.drawImage(SPf, px - rr * 3, py - rr * 3, rr * 6, rr * 6);
      x.fillStyle = "#FF6A3A";
      x.beginPath();
      x.arc(px, py, rr, 0, 6.283);
      x.fill();
      x.fillStyle = "#FFE6D8";
      x.beginPath();
      x.arc(px - rr * 0.25, py - rr * 0.25, rr * 0.42, 0, 6.283);
      x.fill();
      if (k >= 1) {
        coin = null;
        cn.big.classList.remove("ign");
        void cn.big.offsetWidth;
        cn.big.classList.add("ign");
        until = c.T + 2.6;
        rg.push({ x: x1, y: y1, t: c.T, dur: 0.9, max: 90, ry: 0.5, lw: 2 });
        burst(x1, y1, 22, 0.7);
        rect = cn.big;
      }
    }
    if (c.T < until && rect) {
      const tr = rangeRect(rect);
      acc += dt * Math.round(36 * c.PF);
      while (acc >= 1) {
        acc--;
        p.push({ x: tr.left + Math.random() * tr.width, y: tr.bottom - R(4, 18), vx: R(-14, 14), vy: -R(40, 115), g: -8, t: 0, l: R(1.2, 2.4), s: R(6, 11), w: R(0, 6.28) });
      }
    }
    for (let i = p.length - 1; i >= 0; i--) {
      const q = p[i];
      q.t += dt;
      if (q.t >= q.l) {
        p.splice(i, 1);
        continue;
      }
      const px = q.x;
      const py = q.y;
      q.vy += q.g * dt;
      q.x += q.vx * dt + (q.w != null ? Math.sin(c.T * 3 + q.w) * 0.4 : 0);
      q.y += q.vy * dt;
      const f = 1 - q.t / q.l;
      x.strokeStyle = `rgba(255,120,80,${0.5 * f})`;
      x.lineWidth = 1.6 * f;
      x.beginPath();
      x.moveTo(px, py);
      x.lineTo(q.x - q.vx * 0.02, q.y - q.vy * 0.02);
      x.stroke();
      x.globalAlpha = f;
      x.drawImage(SPf, q.x - q.s * f, q.y - q.s * f, q.s * 2 * f, q.s * 2 * f);
    }
    x.globalAlpha = 1;
  }

  function dispose() {
    timers.forEach((t) => window.clearTimeout(t));
    c.hooks.strikeFX = undefined;
    c.hooks.coinFX = undefined;
    stage.style.removeProperty("--coin");
  }
  return { draw, strikeFX, coinFX, dispose };
}
