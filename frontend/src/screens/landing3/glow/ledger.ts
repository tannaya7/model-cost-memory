/** The ledger: embers rise and settle into the saving number as it counts up. */
import { clamp, eio, lerp, R, type Ctx } from "./ctx";

interface Ember {
  x: number;
  y: number;
  sx: number;
  sy: number;
  t: number;
  l: number;
  h: number[];
  calm?: number;
}

export function createLedger(c: Ctx) {
  const led = c.q("#led");
  const cnt = c.q("#cnt");
  const n2 = c.q(".n2", led);
  const to = Number(cnt.dataset.to);
  const LS = { t0: null as number | null, em: [] as Ember[], acc: 0, ng: 0 };
  const timers: number[] = [];
  let rafId = 0;

  function start() {
    if (c.RM || LS.t0 != null) return;
    LS.t0 = c.T;
    timers.push(
      window.setTimeout(() => {
        const t0 = performance.now();
        const f = (t: number) => {
          const k = Math.min(1, (t - t0) / 1900);
          cnt.textContent = Math.round(to * (1 - Math.pow(1 - k, 4))).toLocaleString("en-US");
          if (k < 1) rafId = requestAnimationFrame(f);
        };
        cnt.textContent = "0";
        rafId = requestAnimationFrame(f);
      }, 500),
    );
  }
  led.addEventListener("shown", start);
  if (c.RM) {
    LS.ng = 1;
    n2.style.setProperty("--ng", "1");
  }

  function draw(dt: number) {
    if (!c.V.l || !c.SP.e) return;
    const x = c.xb;
    const r = n2.getBoundingClientRect();
    const tx = r.left + r.width * 0.5;
    const ty = r.top + r.height * 0.55;
    const col = c.gcol();
    if (!c.RM && LS.t0 != null) {
      const t = c.T - LS.t0;
      const add = (e: Ember) => {
        e.sx = e.x;
        e.sy = e.y;
        LS.em.push(e);
      };
      if (t < 3.4 && t > 0.4) {
        LS.acc += dt * Math.round(24 * c.PF);
        while (LS.acc >= 1) {
          LS.acc--;
          add({ x: tx + R(-300, 300), y: ty + R(110, 330), sx: 0, sy: 0, t: 0, l: R(1, 1.7), h: [] });
        }
      } else if (t >= 3.4) {
        LS.acc += dt * 1.4;
        while (LS.acc >= 1) {
          LS.acc--;
          add({ x: tx + R(-160, 160), y: ty + R(60, 140), sx: 0, sy: 0, t: 0, l: R(1.6, 2.4), h: [], calm: 1 });
        }
      }
      LS.ng = lerp(LS.ng, t < 3.6 ? clamp((t - 0.4) / 2.4) : 0.75 + 0.2 * Math.sin(c.T * 1.1), 0.08);
      n2.style.setProperty("--ng", LS.ng.toFixed(3));
    }
    x.lineCap = "round";
    for (let i = LS.em.length - 1; i >= 0; i--) {
      const e = LS.em[i];
      e.t += dt;
      const k = e.t / e.l;
      if (k >= 1) {
        LS.em.splice(i, 1);
        if (!e.calm) LS.ng = Math.min(1, LS.ng + 0.03);
        c.gl(x, c.SP.e, tx + R(-30, 30), ty + R(-12, 12), 24, 0.5);
        continue;
      }
      const p = eio(k);
      const px = lerp(e.sx, tx, p) + Math.sin(k * 6 + e.sx) * 14 * (1 - p);
      const py = lerp(e.sy, ty, p);
      e.h.push(px, py);
      if (e.h.length > 12) e.h.splice(0, 2);
      if (e.h.length >= 4) {
        const g = x.createLinearGradient(px, py, e.h[0], e.h[1]);
        g.addColorStop(0, `rgba(${col},${0.55 * c.LK})`);
        g.addColorStop(1, `rgba(${col},0)`);
        x.globalAlpha = 1;
        x.strokeStyle = g;
        x.lineWidth = 1.8;
        x.beginPath();
        x.moveTo(px, py);
        for (let q = e.h.length - 2; q >= 0; q -= 2) x.lineTo(e.h[q], e.h[q + 1]);
        x.stroke();
      }
      c.gl(x, c.SP.e, px, py, 9, (e.calm ? 0.5 : 0.9) * (1 - k * 0.4));
    }
    c.gl(x, c.SP.e, tx, ty, r.width * 0.8 + 30, 0.16 * LS.ng);
  }
  function dispose() {
    led.removeEventListener("shown", start);
    timers.forEach((t) => window.clearTimeout(t));
    cancelAnimationFrame(rafId);
    n2.style.removeProperty("--ng");
  }
  return { draw, dispose };
}
