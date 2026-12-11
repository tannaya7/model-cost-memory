/** Gather: 36 dots of light are pulled into three rings, each one named, then locked into a task node. */
import { GATHER } from "../copy";
import { lerp, NS, seeded, type Ctx } from "./ctx";

interface Dot {
  el: SVGCircleElement;
  c: number;
  a: number;
  r: number;
  x0: number;
  y0: number;
  x: number;
  y: number;
  vx: number;
  vy: number;
  ph: number;
  go: number;
  h: number[];
  i: number;
}

export function createGather(c: Ctx) {
  const GC = GATHER.groups;
  const gsc = c.q("#gsc");
  const gsv = c.q<SVGSVGElement>(".gsv", gsc);
  const gdots = c.q("#gdots");
  const gla = c.q("#gl");
  const rnd = seeded(11);
  const dots: Dot[] = [];
  const timers: number[] = [];
  const ivs: number[] = [];
  let t0: number | null = null;
  const lit = [0, 0, 0];
  const lk = [-9, -9, -9];
  const ty = [0, 0, 0];

  let i = 0;
  GC.forEach((g, ci) => {
    for (let k = 0; k < g[3]; k++) {
      const a = k * 2.4;
      const r = 7 + Math.sqrt(k) * 9.5;
      const el = document.createElementNS(NS, "circle");
      el.setAttribute("class", "dt");
      el.setAttribute("r", "4.2");
      gdots.appendChild(el);
      const x0 = 30 + rnd() * 660;
      const y0 = 20 + rnd() * 270;
      dots.push({ el, c: ci, a, r, x0, y0, x: x0, y: y0, vx: 0, vy: 0, ph: i * 1.7, go: 0, h: [], i: i++ });
    }
    gla.insertAdjacentHTML(
      "beforeend",
      `<ellipse class="ring" cx="${g[0]}" cy="${g[1]}" rx="76" ry="66"/><rect class="tnode" x="${g[0] - 9}" y="${g[1] - 66 - 9}" width="18" height="18" rx="4"/><text class="gt" data-t="${g[2]}" x="${g[0]}" y="258" text-anchor="middle">${GATHER.unnamed}</text><rect class="gcar" width="2.2" height="17" y="244"/><text class="gs" x="${g[0]}" y="278" text-anchor="middle">${g[3] * 3} ${GATHER.callsSuffix}</text>`,
    );
  });
  const ring = c.qa<SVGElement>(".ring", gla);
  const node = c.qa<SVGElement>(".tnode", gla);
  const txt = c.qa<SVGTextElement>(".gt", gla);
  const car = c.qa<SVGElement>(".gcar", gla);

  const lockGroup = (n: number) => {
    lk[n] = c.T;
    ring[n].classList.add("lk");
    node[n].classList.add("on");
  };
  const nameGroup = (n: number) => {
    const t = txt[n];
    const w = t.dataset.t || "";
    let k = 0;
    ty[n] = 1;
    car[n].classList.add("on");
    const iv = window.setInterval(() => {
      k++;
      t.textContent = w.slice(0, k);
      if (k >= w.length) {
        window.clearInterval(iv);
        timers.push(
          window.setTimeout(() => {
            ty[n] = 0;
            car[n].classList.remove("on");
            lockGroup(n);
          }, 350),
        );
      }
    }, 55);
    ivs.push(iv);
  };
  function start() {
    if (t0 != null) return;
    t0 = c.T;
    dots.forEach((d) => (d.go = c.T + 0.25 + d.i * 0.03));
    txt.forEach((_t, n) => timers.push(window.setTimeout(() => nameGroup(n), 2200 + n * 500)));
  }
  const onShown = () => {
    if (!c.RM) start();
  };
  gsc.addEventListener("shown", onShown);

  if (c.RM) {
    dots.forEach((d) => {
      const g = GC[d.c];
      d.x = g[0] + Math.cos(d.a) * d.r;
      d.y = g[1] + Math.sin(d.a) * d.r * 0.8;
      d.el.setAttribute("cx", d.x.toFixed(1));
      d.el.setAttribute("cy", d.y.toFixed(1));
    });
    txt.forEach((t, n) => {
      t.textContent = t.dataset.t || "";
      lk[n] = 0;
      ring[n].classList.add("lk");
      node[n].classList.add("on");
    });
    lit[0] = lit[1] = lit[2] = 1;
    t0 = 0;
  } else
    dots.forEach((d) => {
      d.el.setAttribute("cx", d.x0.toFixed(1));
      d.el.setAttribute("cy", d.y0.toFixed(1));
    });

  function draw(dt: number) {
    if (!c.V.g || !c.SP.e) return;
    const x = c.xb;
    const r = gsv.getBoundingClientRect();
    const s = r.width / 720;
    const col = c.gcol();
    const on = t0 != null && !c.RM;
    const P = (px: number, py: number): [number, number] => [r.left + px * s, r.top + py * s];
    x.lineCap = "round";
    for (const d of dots) {
      let sp = 0;
      if (on && c.T >= d.go) {
        const cc = GC[d.c];
        const a = d.a + (c.T - (t0 as number)) * 0.12;
        const tx = cc[0] + Math.cos(a) * d.r;
        const tyy = cc[1] + Math.sin(a) * d.r * 0.8;
        const dx = tx - d.x;
        const dy = tyy - d.y;
        const ds = Math.hypot(dx, dy);
        const sw = 1.1 * Math.min(1, ds / 90);
        d.vx += (dx * 10 - d.vx * 4.6 - dy * sw * 2.2) * dt;
        d.vy += (dy * 10 - d.vy * 4.6 + dx * sw * 2.2) * dt;
        d.x += d.vx * dt;
        d.y += d.vy * dt;
        sp = Math.hypot(d.vx, d.vy);
      } else if (!c.RM) {
        d.x = d.x0 + Math.sin(c.T * 0.7 + d.ph) * 5;
        d.y = d.y0 + Math.cos(c.T * 0.6 + d.ph) * 4;
      }
      if (!c.RM) {
        d.el.setAttribute("cx", d.x.toFixed(1));
        d.el.setAttribute("cy", d.y.toFixed(1));
      }
      d.h.push(d.x, d.y);
      if (d.h.length > 14) d.h.splice(0, 2);
      const [px, py] = P(d.x, d.y);
      if (sp > 14 && d.h.length >= 4) {
        const [qx, qy] = P(d.h[0], d.h[1]);
        const g = x.createLinearGradient(px, py, qx, qy);
        g.addColorStop(0, `rgba(${col},${0.6 * c.LK})`);
        g.addColorStop(1, `rgba(${col},0)`);
        x.globalAlpha = 1;
        x.strokeStyle = g;
        x.lineWidth = 2;
        x.beginPath();
        x.moveTo(px, py);
        for (let k = d.h.length - 2; k >= 0; k -= 2) {
          const [a, b] = P(d.h[k], d.h[k + 1]);
          x.lineTo(a, b);
        }
        x.stroke();
      }
      c.gl(x, c.SP.e, px, py, sp > 14 ? 13 : 11, sp > 14 ? 0.85 : 0.55);
    }
    GC.forEach((cc, n) => {
      const tl = t0 != null && c.T > t0 + 1.7 + n * 0.3;
      lit[n] = lerp(lit[n], tl ? 1 : 0, c.RM ? 1 : 0.04);
      const L = lit[n];
      if (L > 0.01) {
        const [px, py] = P(cc[0], cc[1]);
        x.globalAlpha = 1;
        x.strokeStyle = `rgba(${col},${0.09 * L * c.LK})`;
        x.lineWidth = 9 * s;
        x.beginPath();
        x.ellipse(px, py, 76 * s, 66 * s, 0, 0, 6.283);
        x.stroke();
        x.strokeStyle = `rgba(${col},${0.5 * L * c.LK})`;
        x.lineWidth = 2;
        x.beginPath();
        x.ellipse(px, py, 76 * s, 66 * s, 0, 0, 6.283);
        x.stroke();
        c.gl(x, c.SP.e as HTMLCanvasElement, px, py, 70 * s, 0.14 * L);
      }
      const k = (c.T - lk[n]) / 1;
      if (k >= 0 && k < 1 && !c.RM) {
        const [px, py] = P(cc[0], cc[1]);
        x.globalAlpha = 1;
        x.strokeStyle = `rgba(${col},${Math.pow(1 - k, 2) * 0.75 * c.LK})`;
        x.lineWidth = 2;
        x.beginPath();
        x.ellipse(px, py, (76 + 60 * k) * s, (66 + 50 * k) * s, 0, 0, 6.283);
        x.stroke();
      }
      if (lk[n] > -5) {
        const [px, py] = P(cc[0], cc[1] - 66);
        c.gl(x, c.SP.e as HTMLCanvasElement, px, py, 26 * s, 0.5 + 0.25 * Math.sin(c.T * 2 + n));
      }
      if (ty[n]) {
        const t = txt[n];
        const len = t.getComputedTextLength ? t.getComputedTextLength() : 0;
        car[n].setAttribute("x", (cc[0] + len / 2 + 2).toFixed(1));
        const [px, py] = P(cc[0] + len / 2 + 3, 252);
        c.gl(x, c.SP.e as HTMLCanvasElement, px, py, 16, 0.9);
      }
    });
  }

  function dispose() {
    gsc.removeEventListener("shown", onShown);
    timers.forEach((t) => window.clearTimeout(t));
    ivs.forEach((t) => window.clearInterval(t));
    gdots.replaceChildren();
    gla.replaceChildren();
  }
  return { draw, start, dispose };
}
