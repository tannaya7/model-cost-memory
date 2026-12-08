/** The river rail: a stream of ember-coins, one per AI call, a scan line that reads each one, and short tags. */
import { CAPS, RAIL } from "../copy";
import { clamp, NS, RT, seeded, type Ctx } from "./ctx";

interface Drop {
  g: SVGGElement;
  i: number;
  y: number;
  py: number;
  sp: number;
  ox: number;
  lane: number;
  gi: number;
  gr: number;
  tl: number;
  wb: number;
  x: number;
  name: string;
  tok: number;
  cost: string;
}
interface Tag extends HTMLElement {
  d?: Drop | null;
  age?: number;
}

const MOD = ["openai · gpt-4o-mini", "anthropic · claude-sonnet", "google · gemini-flash", "openai · gpt-4o", "anthropic · claude-haiku", "google · gemini-pro"];
const MODE: Record<string, [number, number, number]> = { calls: [0.85, 16, 26], groups: [0.45, 14, 16], tasks: [0.5, 13, 12], savings: [0.4, 13, 10] };

export function createRail(c: Ctx) {
  const rail = c.q("#rail");
  const rv = c.q<SVGGElement>("#riv");
  const dr = c.q<SVGGElement>("#drops");
  const scanEl = c.q("#scan");
  const tip = c.q("#tip");
  const TAGS = c.qa<Tag>(".tg2");
  const rnd = seeded(7);
  const drops: Drop[] = [];
  let hov: Drop | null = null;
  let tagI = 0;

  const stat = (d: Drop) => {
    const m = Math.floor(rnd() * MOD.length);
    d.name = MOD[m];
    d.tok = Math.round(200 + rnd() * 5000);
    d.cost = (d.tok * (0.000004 + m * 0.000003)).toFixed(4);
  };
  for (let i = 0; i < 17; i++) {
    const g = document.createElementNS(NS, "g") as SVGGElement;
    g.innerHTML = '<circle r="5"/><rect x="-5.5" y="-5.5" width="11" height="11" rx="2"/><circle class="cr" r="1.7"/>';
    if (i % 4 === 0) g.setAttribute("class", "v");
    dr.appendChild(g);
    const d: Drop = { g, i, y: 0, py: 0, sp: 34 + rnd() * 38, ox: 0, lane: i % 3, gi: 0.8, gr: 16, tl: 26, wb: Math.sin(i * 2.3) * 5, x: 0, name: "", tok: 0, cost: "0" };
    stat(d);
    drops.push(d);
  }

  function geo() {
    const r = rail.getBoundingClientRect();
    c.W = r.width;
    c.H = r.height;
    c.CX = c.W / 2 + 4;
    c.GY = c.H * 0.38;
    let a = "";
    let b = "";
    for (let y = -10; y <= c.H + 10; y += 8) {
      const x = c.CX + 9 * Math.sin(y / 55);
      a += (y < 0 ? "M" : "L") + (x - 9).toFixed(1) + " " + y;
      b += (y < 0 ? "M" : "L") + (x + 9).toFixed(1) + " " + y;
    }
    rv.innerHTML = '<path d="' + a + '"/><path d="' + b + '"/>';
    drops.forEach((d, i) => {
      d.y = d.py = (i / drops.length) * c.H;
    });
    c.q("#gz").style.top = c.GY + "px";
    scanEl.style.top = c.GY + "px";
    c.q("#seal").style.top = c.GY - 15 + "px";
  }

  function readCall(d: Drop) {
    if (scanEl.animate) scanEl.animate([{ opacity: 0, transform: "scaleX(.3)" }, { opacity: 1, transform: "scaleX(1)", offset: 0.2 }, { opacity: 0, transform: "scaleX(1)" }], { duration: 750, easing: "ease-out" });
    c.eyeP = 1;
    c.spend = Math.min(1.4, c.spend + 0.1 + +d.cost * 6);
    if (c.cm === "calls" && c.SA) c.addRipple();
    if (c.W > 60 && !TAGS.some((q) => q.d && Math.abs(q.d.y - d.y) < 52)) {
      const t = TAGS[tagI++ % 3];
      t.d = d;
      t.age = 0;
      t.replaceChildren();
      const parts: Array<[string, string]> = [["i", d.name.split(" · ")[1]], ["i", d.tok.toLocaleString("en-US") + " tok"], ["b", "$" + d.cost]];
      for (const [tag, text] of parts) {
        const el = document.createElement(tag);
        el.textContent = text;
        t.appendChild(el);
      }
      if (t.animate) t.animate([{ opacity: 0, clipPath: "inset(0 100% 0 0)" }, { opacity: 1, clipPath: "inset(0 0 0 0)" }], { duration: 380, easing: "steps(8)", fill: "forwards" }).finished.catch(() => {});
    }
  }

  function step(dt: number, sv: number) {
    const spm = c.cm === "savings" ? 0.38 : 1;
    for (const d of drops) {
      d.py = d.y;
      if (!hov || hov !== d) d.y += (d.sp + sv * 26) * dt * spm;
      if (d.y > c.H + 10) {
        d.y = -10;
        d.py = -10;
        stat(d);
      }
      const lane = (d.lane - 1) * (c.cm === "groups" || c.cm === "tasks" ? 19 : 0);
      d.ox += (lane - d.ox) * 0.07;
      const x = c.CX + 9 * Math.sin(d.y / 55) + d.ox + (c.cm === "calls" || c.cm === "savings" ? d.wb : 0);
      d.x = x;
      d.g.setAttribute("transform", "translate(" + x.toFixed(1) + "," + d.y.toFixed(1) + ")");
      if (!c.RM && d.py < c.GY && d.y >= c.GY && dt > 0) readCall(d);
    }
  }
  /** Place the coins once, for the calm still frame. */
  function place() {
    step(0, 0);
  }

  function tagsUpd(dt: number) {
    for (const t of TAGS) {
      if (!t.d) continue;
      t.age = (t.age ?? 0) + dt;
      const d = t.d;
      const x = Math.min(d.x + 8, c.W + 24 - 70);
      t.style.transform = "translate(" + x.toFixed(1) + "px," + (d.y + 9).toFixed(1) + "px)";
      if ((t.age ?? 0) > 1.7 || d.y > c.H) {
        t.d = null;
        t.getAnimations?.().forEach((a) => a.cancel());
        t.style.opacity = "0";
      } else t.style.opacity = String(clamp((2.2 - (t.age ?? 0)) * 1.4));
    }
  }

  const onMove = (e: PointerEvent) => {
    const r = rail.getBoundingClientRect();
    const mx = e.clientX - r.left;
    const my = e.clientY - r.top;
    let b: Drop | null = null;
    let bd = 26;
    for (const d of drops) {
      const q = Math.hypot(d.x - mx, d.y - my);
      if (q < bd) {
        bd = q;
        b = d;
      }
    }
    hov = b;
    if (b) {
      const cost = document.createElement("b");
      cost.textContent = "$" + b.cost;
      tip.replaceChildren(b.name, document.createElement("br"), `${b.tok.toLocaleString("en-US")} tokens · `, cost, ` ${RAIL.tipSample}`);
      tip.style.left = e.clientX + 16 + "px";
      tip.style.top = e.clientY - 10 + "px";
      tip.style.opacity = "1";
    } else tip.style.opacity = "0";
  };
  const onLeave = () => {
    hov = null;
    tip.style.opacity = "0";
  };
  rail.style.pointerEvents = "auto";
  rail.addEventListener("pointermove", onMove);
  rail.addEventListener("pointerleave", onLeave);

  function draw() {
    const x = c.xb;
    const col = c.gcol();
    x.globalAlpha = 1;
    x.lineCap = "round";
    x.lineJoin = "round";
    x.strokeStyle = `rgba(${col},${0.05 * c.LK * c.GK})`;
    x.lineWidth = 26;
    x.beginPath();
    for (let y = -10; y <= c.H + 10; y += 12) {
      const px = c.CX + 9 * Math.sin(y / 55);
      if (y < 0) x.moveTo(px, y + RT);
      else x.lineTo(px, y + RT);
    }
    x.stroke();
    x.strokeStyle = `rgba(${col},${0.09 * c.LK * c.GK})`;
    x.lineWidth = 4;
    x.stroke();
    for (const d of drops) {
      const m = MODE[c.cm || "calls"] || MODE.calls;
      const v = d.g.classList.contains("v");
      let [gi, gr] = m;
      const tl = m[2];
      if (c.cm === "savings" && v) {
        gi = 0.95;
        gr = 26;
      }
      d.gi += (gi - d.gi) * 0.06;
      d.gr += (gr - d.gr) * 0.06;
      d.tl += (tl * c.PF - d.tl) * 0.06;
      const y = d.y + RT;
      if (d.tl > 2) {
        const g = x.createLinearGradient(d.x, y, d.x, y - d.tl);
        g.addColorStop(0, `rgba(${col},${0.6 * d.gi * c.LK})`);
        g.addColorStop(1, `rgba(${col},0)`);
        x.strokeStyle = g;
        x.lineWidth = 2.2;
        x.beginPath();
        x.moveTo(d.x, y);
        for (let k = 1; k <= 4; k++) {
          const yy = d.y - (k * d.tl) / 4;
          x.lineTo(c.CX + 9 * Math.sin(yy / 55) + d.ox + (c.cm === "calls" || c.cm === "savings" ? d.wb : 0), yy + RT);
        }
        x.stroke();
      }
      if (c.SP.e) c.gl(x, c.SP.e, d.x, y, d.gr, d.gi * (0.8 + 0.2 * c.GK));
    }
  }

  /** The caption under the rail follows the mode. */
  function setCaption(mode: keyof typeof CAPS) {
    c.q("#cap").textContent = CAPS[mode];
  }

  function dispose() {
    rail.removeEventListener("pointermove", onMove);
    rail.removeEventListener("pointerleave", onLeave);
    for (const t of TAGS) t.getAnimations?.().forEach((a) => a.cancel());
    scanEl.getAnimations?.().forEach((a) => a.cancel());
    dr.replaceChildren();
    rv.replaceChildren();
  }

  return { geo, step, place, tagsUpd, draw, setCaption, dispose };
}
