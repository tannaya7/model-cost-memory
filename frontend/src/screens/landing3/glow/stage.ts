/** The heron's stage: which pose and mode the page is in, the eye and rim light, the dusk water and ripples. */
import type { Mode } from "../copy";
import { clamp, type Ctx } from "./ctx";

const EYE: Record<string, [number, number]> = { stand: [97, 48], watch: [47, 84], strike: [5, 348], catch: [98, 49] };

export function createStage(c: Ctx, setCaption: (m: Mode) => void) {
  const stage = c.q("#stage");
  const ssv = c.q<SVGSVGElement>("svg", stage);
  const rs = c.q("#rsv");
  const poses = c.qa(".pose", stage);
  const pe = c.qa("[data-pose]");
  const me = c.qa("[data-mode]");
  const eg1 = c.q("#eg1");
  const eg2 = c.q("#eg2");
  const eyeg = c.q("#eyeg");
  const rp: Array<{ t: number }> = [];
  const glm: Array<{ u: number; v: number; ph: number; sp: number; w: number }> = [];
  for (let i = 0; i < 34; i++) glm.push({ u: Math.random(), v: Math.pow(Math.random(), 0.8), ph: Math.random() * 6.28, sp: 0.5 + Math.random() * 1.1, w: 8 + Math.random() * 30 });
  let ex = 97;
  let ey = 48;
  let lx = 0;
  let ly = 0;
  let lastRim = -1;
  c.addRipple = () => {
    if (rp.length < 6) rp.push({ t: 0 });
  };

  function geo() {
    if (window.innerWidth > 1000) {
      const r = ssv.getBoundingClientRect();
      c.SA = { l: r.left, t: r.top, w: r.width, h: r.height, s: r.width / 390 };
    } else c.SA = null;
  }

  /** Which pose and mode the scroll position calls for. */
  function upd() {
    const vh = window.innerHeight;
    let p = "stand";
    let m: Mode = "calls";
    for (const e of pe) if (e.getBoundingClientRect().top < vh * 0.6) p = e.dataset.pose || p;
    for (const e of me) {
      const r = e.getBoundingClientRect();
      if (r.top < vh * 0.5 && r.bottom > vh * 0.5) m = (e.dataset.mode as Mode) || m;
    }
    if (p !== c.cp) {
      const prev = c.cp;
      c.cp = p;
      poses.forEach((x) => x.classList.toggle("on", x.dataset.p === p));
      if (!c.RM && prev) {
        if (p === "strike") c.hooks.strikeFX?.();
        if (p === "catch") timers.push(window.setTimeout(() => c.hooks.coinFX?.(), 450));
      }
    }
    if (m !== c.cm) {
      c.cm = m;
      rs.setAttribute("class", "m-" + m);
      setCaption(m);
    }
    const mp = Math.max(1, document.documentElement.scrollHeight - vh);
    c.PROG = clamp(window.scrollY / mp);
  }
  const timers: number[] = [];

  /** Dusk water, a moon in the dark, glimmers on the water. */
  function ambient() {
    const SA = c.SA;
    if (!SA) return;
    const x = c.xb;
    const cx = SA.l + SA.w * 0.5;
    const wy = c.sy(378);
    const k = c.GK;
    const col = c.gcol();
    const s = SA.s;
    x.globalAlpha = 1;
    let g = x.createRadialGradient(cx, wy - 90 * s, 10, cx, wy - 60 * s, SA.w * 0.95);
    g.addColorStop(0, `rgba(${col},${0.22 * k * c.LK})`);
    g.addColorStop(0.5, `rgba(${col},${0.065 * k * c.LK})`);
    g.addColorStop(1, `rgba(${col},0)`);
    x.fillStyle = g;
    x.fillRect(SA.l - SA.w * 0.7, SA.t - SA.h * 0.3, SA.w * 2.4, SA.h * 1.6);
    const mx = SA.l + SA.w * 0.84;
    const my = SA.t + SA.h * 0.12;
    const H2 = Math.max(20, c.VH - wy);
    if (c.dark) {
      if (c.SP.p) c.gl(x, c.SP.p, mx, my, SA.w * 0.3, 0.17 * (0.85 + 0.15 * k), 1);
      x.globalAlpha = 0.55;
      x.fillStyle = "rgb(242,239,233)";
      x.beginPath();
      x.arc(mx, my, s * 10, 0, 6.283);
      x.fill();
      for (let i = 0; i < 8; i++) {
        const y = wy + 6 + (i * H2) / 9;
        const len = (34 - i * 3) * s * 1.6;
        const xx = mx + Math.sin(c.T * 0.8 + i * 1.3) * 6;
        x.fillStyle = `rgba(242,239,233,${0.2 * (1 - i / 9) * (0.7 + 0.3 * Math.sin(c.T * 1.7 + i))})`;
        x.fillRect(xx - len / 2, y, len, 1.3);
      }
    }
    const gc = c.dark ? "255,185,150" : "214,61,18";
    for (const q of glm) {
      const xx = SA.l + SA.w * (-0.1 + 1.2 * q.u);
      const y = wy + 4 + H2 * q.v * 0.95 + Math.sin(c.T * 0.6 + q.ph) * 1.2;
      const tw = Math.pow(Math.max(0, Math.sin(c.T * q.sp + q.ph)), 3);
      const fall = Math.exp(-Math.pow((xx - cx) / (SA.w * 0.62), 2));
      const a = (0.06 + 0.5 * tw) * k * fall * c.LK;
      const len = q.w * (0.6 + q.v) * s * 2.2;
      x.fillStyle = `rgba(${gc},${a})`;
      x.fillRect(xx - len / 2, y, len, 1.3);
    }
    const hz = x.createLinearGradient(SA.l - 30, 0, SA.l + SA.w + 30, 0);
    hz.addColorStop(0, `rgba(${col},0)`);
    hz.addColorStop(0.5, `rgba(${col},${0.28 * k * c.LK})`);
    hz.addColorStop(1, `rgba(${col},0)`);
    x.fillStyle = hz;
    x.fillRect(SA.l - 30, wy, SA.w + 60, 1.2);
  }

  function ripples(dt: number) {
    const SA = c.SA;
    if (!SA) return;
    const x = c.xb;
    const wy = c.sy(378);
    const col = c.gcol();
    for (let i = rp.length - 1; i >= 0; i--) {
      const p = rp[i];
      p.t += dt;
      const k = p.t / 2.6;
      if (k >= 1) {
        rp.splice(i, 1);
        continue;
      }
      const r = SA.s * (8 + k * 170);
      const a = Math.pow(1 - k, 1.6) * 0.6 * c.LK * c.GK;
      for (const [x0, lw, aa] of [[c.sx(160), 1.4, 1], [c.sx(160), 5, 0.3]]) {
        x.strokeStyle = `rgba(${col},${a * aa})`;
        x.lineWidth = lw;
        x.beginPath();
        x.ellipse(x0, wy + 2, r, r * 0.2, 0, 0, 6.283);
        x.stroke();
      }
    }
  }

  /** The eye follows the page, glows when a call is read, and the rim light grows as you scroll. */
  function stageUpd(dt: number) {
    const SA = c.SA;
    if (!SA) return;
    const t = EYE[c.cp || "stand"];
    // calm motion draws one still frame, so the eye goes straight to its place instead of gliding there
    const glide = c.RM ? 1 : 0.1;
    ex += (t[0] - ex) * glide;
    ey += (t[1] - ey) * glide;
    let tx = 50;
    let ty = 56 + c.GY;
    const hb = c.V.tb ? document.querySelector<HTMLElement>(".th3 .tb tr.hot .bar") : null;
    if (c.V.tb && hb) {
      const r = hb.getBoundingClientRect();
      tx = r.left + r.width / 2;
      ty = r.top + 5;
    }
    const dx = tx - c.sx(ex);
    const dy = ty - c.sy(ey);
    const dd = Math.hypot(dx, dy) || 1;
    lx += ((dx / dd) * 2.4 - lx) * 0.07;
    ly += ((dy / dd) * 2.4 - ly) * 0.07;
    eyeg.style.transform = `translate(${(ex + lx).toFixed(2)}px,${(ey + ly).toFixed(2)}px)`;
    c.eyeP = Math.max(0, c.eyeP - dt * 1.6);
    const boost = c.cp === "strike" ? 0.6 : 0;
    const sb = Math.sin(c.T * 1.6) * 0.1;
    eg1.setAttribute("r", (9 + 5 * c.eyeP + boost * 8 + (c.cp === "watch" || c.cp === "strike" ? 3 : 0)).toFixed(1));
    eg1.style.opacity = String(clamp(0.55 + 0.45 * c.eyeP + boost + sb + (c.cp === "watch" ? 0.2 : 0)));
    eg2.setAttribute("r", (1.9 + c.eyeP * 0.6).toFixed(2));
    const rim = clamp(0.55 + 0.45 * c.PROG + 0.25 * c.eyeP + boost * 0.5, 0, 1.2);
    if (Math.abs(rim - lastRim) > 0.01) {
      lastRim = rim;
      stage.style.setProperty("--rim", rim.toFixed(2));
    }
    if ((c.V.tb && c.cp === "watch") || (c.V.tb && c.cp === "stand")) {
      const x = c.xb;
      const ax = c.sx(ex + lx);
      const ay = c.sy(ey + ly);
      const g = x.createLinearGradient(ax, ay, tx, ty);
      const col = c.gcol();
      g.addColorStop(0, `rgba(${col},${0.22 * c.LK})`);
      g.addColorStop(1, `rgba(${col},0)`);
      x.globalAlpha = 1;
      x.strokeStyle = g;
      x.lineWidth = 1.2;
      x.beginPath();
      x.moveTo(ax, ay);
      x.lineTo(tx, ty);
      x.stroke();
    }
  }

  function dispose() {
    timers.forEach((t) => window.clearTimeout(t));
  }

  return { geo, upd, ambient, ripples, stageUpd, dispose, stage };
}
