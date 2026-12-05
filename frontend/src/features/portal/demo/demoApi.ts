import { apiFetch } from "../../../shared/api/apiFetch";
import { DEMO } from "../copy";
import { isMockMode, MOCK_DEMO_ORG, rememberPersona, type DemoPersona } from "./persona";

/** Shapes of GET /v1/demo/personas and POST /v1/demo/session (auth/portal_schemas.py and portal_demo.py). */
export type DemoPersonaInfo = { persona: DemoPersona; title: string; what_you_see: string };
export type DemoPersonas = { company_name: string; personas: DemoPersonaInfo[]; note: string };
export type DemoStarted = { persona: DemoPersona; expires_in_seconds: number; company_id: string };

const builtIn = (): DemoPersonas => ({
  company_name: "Northwind Labs",
  note: DEMO.sampleNote,
  personas: (["admin", "manager", "employee"] as const).map((p) => ({ persona: p, title: DEMO.personas[p].title, what_you_see: DEMO.personas[p].sees })),
});

/** The three choices. Without a server the page's own words are used. */
export async function fetchPersonas(): Promise<DemoPersonas> {
  if (isMockMode()) return builtIn();
  return apiFetch<DemoPersonas>("/v1/demo/personas");
}

/** Become one of the three people. With a server this sets the sample cookie; without one the choice stays in the browser. */
export async function startDemoSession(persona: DemoPersona): Promise<DemoStarted> {
  if (isMockMode()) {
    rememberPersona(persona);
    return { persona, expires_in_seconds: 7200, company_id: MOCK_DEMO_ORG };
  }
  const out = await apiFetch<DemoStarted>("/v1/demo/session", { method: "POST", body: JSON.stringify({ persona }) });
  rememberPersona(out.persona);
  return out;
}
