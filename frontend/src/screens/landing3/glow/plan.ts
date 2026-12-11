/** Subscriptions: the vessels glow with how full they are, and spill light over the allowance line. */
import { R, type Ctx } from "./ctx";

interface Spill {
  x: number;
  y: number;
  vx: number;
  vy: number;
  t: number;
  l: number;
  s: number;
}

export function createPlan(c: Ctx) {
  const bars = c.qa("#wk i b");
  const ps: Spill[] = [];
  let spill = 0;

  function draw(dt: number) {
    if (!c.V.p || !c.SP.e) return;
    const x = c.xb;
    for (const b of bars) {
      const r = b.getBoundingClientRect();
      if (r.height < 3) continue;
      const px = r.left + r.width / 2;
      c.gl(x, c.SP.e, px, r.top, r.width * 0.9 + 14, 0.32 + 0.3 * (r.height / 200));
      if (b.classList.contains("over") && !c.RM) {
        spill += dt * 6 * c.PF;
        while (spill >= 1) {
          spill--;
          ps.push({ x: px + R(-r.width / 2, r.width / 2), y: r.top + R(0, 6), vx: R(-14, 14), vy: -R(18, 46), t: 0, l: R(0.9, 1.7), s: R(5, 9) });
        }
      }
    }
    if (c.RM && !ps.length) {
      for (const b of bars) {
        if (b.classList.contains("over")) {
          const r = b.getBoundingClientRect();
          for (let k = 0; k < 5; k++) ps.push({ x: r.left + r.width / 2 + R(-14, 14), y: r.top - k * 9, vx: 0, vy: 0, t: 0.3, l: 2, s: 7 });
        }
      }
    }
    for (let i = ps.length - 1; i >= 0; i--) {
      const p = ps[i];
      if (!c.RM) p.t += dt;
      if (p.t >= p.l) {
        ps.splice(i, 1);
        continue;
      }
      p.x += p.vx * dt;
      p.y += p.vy * dt;
      c.gl(x, c.SP.e, p.x, p.y, p.s * (1 - (p.t / p.l) * 0.5), 1 - p.t / p.l);
    }
  }
  return { draw };
}
