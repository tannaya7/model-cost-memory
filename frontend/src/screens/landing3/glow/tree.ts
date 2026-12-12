/** Companies: veins of light run along the branches; unseen branches fall dark; small groups dissolve into fog. */
import { COMPANY, type ViewKey } from "../copy";
import { lerp, type Ctx } from "./ctx";

/** id, name, people, x, y, who sees it (adm is implied), hidden under 5 */
const TN: ReadonlyArray<readonly [string, string, string, number, number, string, number]> = [
  ["root", "Acme", "83 people", 445, 20, "adm", 0],
  ["sup", "Support", "24 people", 200, 125, "sup", 0],
  ["dat", "Data", "12 people", 515, 125, "", 0],
  ["sal", "Sales", "31 people", 700, 125, "", 0],
  ["t1", "Tier 1", "14 people", 70, 245, "sup emp", 0],
  ["t2", "Tier 2", "7 people", 200, 245, "sup", 0],
  ["esc", "Escalations", "3 people", 330, 245, "sup", 1],
  ["ml", "Models", "8 people", 455, 245, "", 0],
  ["an", "Analytics", "4 people", 575, 245, "", 1],
  ["fl", "Field team", "3 people", 700, 245, "", 1],
];
const TP: Record<string, string> = { t1: "sup", t2: "sup", esc: "sup", ml: "dat", an: "dat", fl: "sal", sup: "root", dat: "root", sal: "root" };

interface Edge {
  pts: number[][];
  lit: number;
  t: number;
  depth: number;
  b: string;
  ph: number;
}
interface Node {
  x: number;
  y: number;
  hid: number;
  lit: number;
  t: number;
  b: string;
}

export function createTree(c: Ctx) {
  const tsv = c.q<SVGSVGElement>("#tsv");
  const trEl = c.q("#tr");
  const edgesG = c.q("#edges");
  const nodesG = c.q("#nodes");
  const tpos: Record<string, (typeof TN)[number]> = {};
  TN.forEach((n) => (tpos[n[0]] = n));
  const ED: Edge[] = [];
  const ND: Node[] = [];
  let e = "";
  let h = "";
  let i = 0;
  TN.forEach((n) => {
    const [id, nm, ct, x, y, b, hid] = n;
    if (TP[id]) {
      const p = tpos[TP[id]];
      const x0 = p[3];
      const y0 = p[4] + 44;
      const c1y = y - 30;
      e += `<path class="ed" data-b="${b}" d="M${x0} ${y0} C${x0} ${c1y} ${x} ${c1y} ${x} ${y}" style="transition-delay:${(0.2 + i * 0.12).toFixed(2)}s"/>`;
      const pts: number[][] = [];
      for (let k = 0; k <= 24; k++) {
        const u = k / 24;
        const m = 1 - u;
        pts.push([m * m * m * x0 + 3 * m * m * u * x0 + 3 * m * u * u * x + u * u * u * x, m * m * m * y0 + 3 * m * m * u * c1y + 3 * m * u * u * c1y + u * u * u * y]);
      }
      ED.push({ pts, lit: 0, t: 1, depth: TP[id] === "root" ? 0 : 1, b, ph: Math.random() });
    }
    h += `<g class="n${hid ? " hid" : ""}" data-b="${b}" style="transition-delay:${(0.5 + i * 0.12).toFixed(2)}s" transform-origin="${x} ${y}"><rect x="${x - 58}" y="${y}" width="116" height="46" rx="3"/><g class="fog"><text class="nm" x="${x}" y="${y + 20}" text-anchor="middle">${nm}</text><text class="ct" x="${x}" y="${y + 36}" text-anchor="middle">${ct}</text></g>${
      hid ? `<g class="mist" style="pointer-events:none"><ellipse cx="${x - 18}" cy="${y + 22}" rx="56" ry="28"/><ellipse cx="${x + 24}" cy="${y + 20}" rx="48" ry="25"/></g><text class="hl" x="${x}" y="${y + 64}" text-anchor="middle">${COMPANY.hidden}</text>` : ""
    }</g>`;
    ND.push({ x, y, hid, lit: 0, t: 1, b });
    i++;
  });
  edgesG.innerHTML = e;
  nodesG.innerHTML = h;

  function setView(k: ViewKey) {
    const nn = c.qa<SVGElement>("#nodes .n");
    const ee = c.qa<SVGElement>("#edges .ed");
    nn.forEach((n, ni) => {
      const b = (n.dataset.b || "").split(" ");
      const vis = k === "adm" || (k === "mgr" && b.includes("sup")) || (k === "emp" && b.includes("emp"));
      n.classList.toggle("dim", !vis);
      n.classList.toggle("you", k === "emp" && b.includes("emp"));
      ND[ni].t = vis && !ND[ni].hid ? (k === "emp" ? 1.3 : 1) : 0;
    });
    ee.forEach((d, ei) => {
      const vis = k === "adm" || (k === "mgr" && (d.dataset.b || "").includes("sup"));
      d.classList.toggle("dim", !vis);
      ED[ei].t = vis ? 1 : 0;
    });
  }
  setView("adm");

  function draw(T: number) {
    if (!c.V.t || !c.SP.e) return;
    const x = c.xb;
    const r = tsv.getBoundingClientRect();
    const s = r.width / 800;
    const cr = trEl.getBoundingClientRect();
    const col = c.gcol();
    x.save();
    x.beginPath();
    x.rect(cr.left, cr.top, cr.width, cr.height);
    x.clip();
    const on = trEl.classList.contains("in") || c.RM;
    for (const ed of ED) {
      ed.lit = lerp(ed.lit, on ? ed.t : 0, c.RM ? 1 : 0.06);
      if (ed.lit < 0.02) continue;
      for (let k = 0; k < 2; k++) {
        const u = (((T * 0.3 + ed.ph + k * 0.5 - ed.depth * 0.35) % 1) + 1) % 1;
        const f = u * 24;
        const ii = Math.min(23, f | 0);
        const q = f - ii;
        const a = ed.pts[ii];
        const b = ed.pts[ii + 1];
        const px = r.left + (a[0] + (b[0] - a[0]) * q) * s;
        const py = r.top + (a[1] + (b[1] - a[1]) * q) * s;
        const tl = Math.max(0, ii - 3);
        const t0 = ed.pts[tl];
        const g = x.createLinearGradient(px, py, r.left + t0[0] * s, r.top + t0[1] * s);
        g.addColorStop(0, `rgba(${col},${0.6 * ed.lit * c.LK})`);
        g.addColorStop(1, `rgba(${col},0)`);
        x.globalAlpha = 1;
        x.strokeStyle = g;
        x.lineWidth = 2;
        x.lineCap = "round";
        x.beginPath();
        x.moveTo(px, py);
        x.lineTo(r.left + t0[0] * s, r.top + t0[1] * s);
        x.stroke();
        c.gl(x, c.SP.e, px, py, 10 * s + 3, 0.9 * ed.lit);
      }
    }
    for (const n of ND) {
      n.lit = lerp(n.lit, on ? n.t : 0, c.RM ? 1 : 0.06);
      if (n.lit > 0.02) c.gl(x, c.SP.e, r.left + n.x * s, r.top + (n.y + 23) * s, 78 * s, 0.2 * n.lit);
    }
    x.restore();
  }
  function dispose() {
    edgesG.replaceChildren();
    nodesG.replaceChildren();
  }
  return { draw, setView, dispose };
}
