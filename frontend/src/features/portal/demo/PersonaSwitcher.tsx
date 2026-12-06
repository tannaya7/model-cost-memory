import { useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { DEMO } from "../copy";
import { Explain } from "../shared/Explain";
import { navFor } from "../shell/nav";
import { usePortal } from "../shell/context";
import { startDemoSession } from "./demoApi";
import { announceBlocked } from "./demoGuard";
import { firstPage, isPersona, PERSONAS, type DemoPersona } from "./persona";

/** Where to go after the switch: the same page when the new person may open it, otherwise their first page. */
export function targetFor(next: DemoPersona, base: string, pathname: string, search: string): string {
  const page = pathname.startsWith(`${base}/`) ? pathname.slice(base.length + 1).split("/")[0] : "";
  const allowed = navFor(next, base).some((i) => i.to === `${base}/${page}`);
  const params = new URLSearchParams(search);
  params.set("as", next);
  if (!allowed) params.delete("scope");
  return `${allowed ? pathname : `${base}/${firstPage(next)}`}?${params.toString()}`;
}

/** "Viewing as: Admin". Changing it switches the person without leaving the page. */
export function PersonaSwitcher() {
  const { role, base } = usePortal();
  const { pathname, search } = useLocation();
  const navigate = useNavigate();
  const [busy, setBusy] = useState(false);
  const current: DemoPersona = isPersona(role) ? role : "admin";
  const change = async (value: string) => {
    if (!isPersona(value) || value === current || busy) return;
    setBusy(true);
    try {
      await startDemoSession(value);
      navigate(targetFor(value, base, pathname, search));
    } catch {
      announceBlocked(DEMO.switchFailed);
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="flex items-center gap-2" data-testid="persona-switcher">
      <label htmlFor="demo-persona" className="text-[13px] text-white/85">{DEMO.viewingAs}</label>
      <select
        id="demo-persona"
        value={current}
        disabled={busy}
        onChange={(e) => void change(e.target.value)}
        className="min-h-9 rounded-md border border-white/40 bg-[#0d1a40] px-2 py-1 text-[13px] font-semibold text-white focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4fd0ee]"
      >
        {PERSONAS.map((p) => <option key={p} value={p}>{DEMO.personaNames[p]}</option>)}
      </select>
      <span className="[&_button]:border-white/40 [&_button]:bg-transparent [&_button]:text-white"><Explain id="demo.persona" about={DEMO.viewingAs} /></span>
    </div>
  );
}
