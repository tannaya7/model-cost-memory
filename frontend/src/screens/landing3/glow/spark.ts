/** Heads-up: the spend line draws itself as light; the spike sends out a shock ring and a lantern flare. */
import { clamp, eo, lerp, type Ctx } from "./ctx";

export function createSpark(c: Ctx) {
  const spk = c.q<SVGSVGElement>("#spk");
  const sbase = c.q<SVGPathElement>(".base", spk);
  const ssp = c.q<SVGPathElement>(".sp", spk);
  const hasGeo = typeof ssp.getTotalLength === "function";
  const Lb = hasGeo ? sbase.getTotalLength() : 1;
  const Ls = hasGeo ? ssp.getTotalLength() : 1;
  let fpk = 0.333;
  if (hasGeo) {
    let m = 1e9;
    for (let i = 0; i <= 200; i++) {
      const pt = ssp.getPointAtLength((Ls * i) / 200);
      if (pt.y < m) {
        m = pt.y;
        fpk = i / 200;
      }
    }
  }
  const SK = { t0: null as number | null, pb: 0, ps: 0, shock: -9, flare: 0, pk: false };
  const dashes = () => {
    sbase.style.strokeDasharray = String(Lb);
    sbase.style.strokeDashoffset = String(Lb * (1 - SK.pb));
    ssp.style.strokeDasharray = String(Ls);
    ssp.style.strokeDashoffset = String(Ls * (1 - SK.ps));
  };
  if (c.RM) {
    SK.pb = SK.ps = 1;
    SK.pk = true;
    SK.flare = 0.8;
    SK.t0 = 0;
    spk.classList.add("pk");
  }
  dashes();
  const onShown = () => {
    if (!c.RM && SK.t0 == null) SK.t0 = c.T;
  };
  spk.addEventListener("shown", onShown);

  function draw() {
    if (!c.V.s || !c.SP.e) return;
    const x = c.xb;
    const r = spk.getBoundingClientRect();
    const s = r.width / 720;
    const col = c.gcol();
    const P = (px: number, py: number): [number, number] => [r.left + px * s, r.top + py * s];
    if (SK.t0 != null && !c.RM) {
      const t = c.T - SK.t0;
      SK.pb = eo((t - 0.15) / 1);
      SK.ps = eo((t - 1.15) / 1.1);
      dashes();
      if (!SK.pk && SK.ps >= fpk) {
        SK.pk = true;
        SK.shock = c.T;
        spk.classList.add("pk");
      }
    }
    if (SK.pk) SK.flare = lerp(SK.flare, 1, c.RM ? 1 : 0.04);
    if (SK.t0 != null && (SK.pb < 1 || SK.ps < 1) && !c.RM && hasGeo) {
      const onS = SK.pb >= 1 && SK.ps > 0;
      const path = onS ? ssp : sbase;
      const L = onS ? Ls : Lb;
      const pr = onS ? SK.ps : SK.pb;
      const hp = path.getPointAtLength(L * pr);
      const [hx, hy] = P(hp.x, hp.y);
      x.globalAlpha = 1;
      x.lineCap = "round";
      const tp = path.getPointAtLength(Math.max(0, L * pr - 60));
      const [tx, ty] = P(tp.x, tp.y);
      const g = x.createLinearGradient(hx, hy, tx, ty);
      g.addColorStop(0, `rgba(${col},${0.8 * c.LK})`);
      g.addColorStop(1, `rgba(${col},0)`);
      x.strokeStyle = g;
      x.lineWidth = 3;
      x.beginPath();
      x.moveTo(hx, hy);
      x.lineTo(tx, ty);
      x.stroke();
      c.gl(x, c.SP.e, hx, hy, 24, 1);
    }
    if (SK.pk) {
      const [px, py] = P(530, 28);
      const f = SK.flare * (1 + 0.12 * Math.sin(c.T * 1.8));
      c.gl(x, c.SP.e, px, py, 46 * s * 1.4 * f, 0.8);
      const g = x.createLinearGradient(px, py - 50 * s, px, py + 80 * s);
      g.addColorStop(0, `rgba(${col},0)`);
      g.addColorStop(0.35, `rgba(${col},${0.28 * c.LK * f})`);
      g.addColorStop(1, `rgba(${col},0)`);
      x.globalAlpha = 1;
      x.fillStyle = g;
      x.fillRect(px - 1.2, py - 50 * s, 2.4, 130 * s);
      const k = (c.T - SK.shock) / 1.3;
      if (k >= 0 && k < 1) {
        for (const [dl, lw] of [[0, 2.2], [0.15, 1.4]]) {
          const kk = clamp(k - dl);
          x.strokeStyle = `rgba(${col},${Math.pow(1 - kk, 1.7) * 0.8 * c.LK})`;
          x.lineWidth = lw;
          x.beginPath();
          x.arc(px, py, (10 + 110 * eo(kk)) * s, 0, 6.283);
          x.stroke();
        }
      }
    }
  }
  function dispose() {
    spk.removeEventListener("shown", onShown);
  }
  return { draw, dispose };
}
