/** Which of the three sample people the visitor is looking through, and how that is remembered.
 *  The server keeps it in a signed cookie; the browser keeps a copy so a page opened without ?as= still knows. */
export type DemoPersona = "admin" | "manager" | "employee";
export const PERSONAS: DemoPersona[] = ["admin", "manager", "employee"];
export const DEMO_PERSONA_KEY = "th_demo_persona";
/** The sample company's address name when the website runs without a server. */
export const MOCK_DEMO_ORG = "northwind";

export const isPersona = (v: unknown): v is DemoPersona => typeof v === "string" && (PERSONAS as string[]).includes(v);

/** The website's built-in sample mode: no server at all. */
export const isMockMode = (): boolean => import.meta.env.VITE_USE_MOCK === "true";

export function storedPersona(): DemoPersona | null {
  try {
    const v = localStorage.getItem(DEMO_PERSONA_KEY);
    return isPersona(v) ? v : null;
  } catch {
    return null;
  }
}

export function rememberPersona(p: DemoPersona): void {
  try {
    localStorage.setItem(DEMO_PERSONA_KEY, p);
  } catch {
    /* storage is off: the address (?as=) still carries the choice */
  }
}

/** The first page for a person: an employee only has their own view. */
export const firstPage = (p: DemoPersona): string => (p === "employee" ? "me" : "home");
