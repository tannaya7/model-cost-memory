/** The real server's answers, captured from the local demo company for each persona (see mocks/portal/real_samples).
 *  File names are <route>.<persona>.json. A body that is only {"detail": ...} is a refusal the server really sent. */
export type Persona = "admin" | "manager" | "employee";
export const PERSONAS: Persona[] = ["admin", "manager", "employee"];

const files = import.meta.glob("../../../mocks/portal/real_samples/*.json", { eager: true, import: "default" }) as Record<string, unknown>;

/** route stem -> persona -> the answer. */
export const REAL: Record<string, Partial<Record<Persona, unknown>>> = {};
for (const [path, body] of Object.entries(files)) {
  const m = /\/([^/]+)\.(admin|manager|employee)\.json$/.exec(path);
  if (!m) continue;
  (REAL[m[1]] ??= {})[m[2] as Persona] = body;
}

/** Where each sample came from (after /v1/organisations/<id>/). */
export const ROUTES: Record<string, string> = {
  home: "home", tree: "tree", breakdown: "breakdown", advisor: "advisor", models_mix: "models/mix", alerts: "alerts", members: "members",
  invites: "invites", accounts: "accounts", managers: "managers", privacy: "privacy", "privacy_acknowledgement-status": "privacy/acknowledgement-status",
  onboarding_status: "onboarding/status", notice: "notice", me: "me", me_usage: "me/usage", me_team: "me/team", "connect-line": "connect-line",
  "keys-to-review": "keys-to-review", notifications: "notifications", notifications_chat: "notifications/chat", domains: "domains",
};

/** Is this sample a refusal (the persona may not ask)? */
export const isRefusal = (body: unknown) => !!body && typeof body === "object" && !Array.isArray(body) && Object.keys(body as object).join() === "detail";
