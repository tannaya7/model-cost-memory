/** The invite check, the join code and the setup line for the sample company, shaped like auth/portal_schemas.py (INVITES AND JOIN).
 *  Magic invite links: "used", "expired", "bad" (not valid) answer with a plain message; anything else is a good link. */
import { http, HttpResponse } from "msw";

const MESSAGES: Record<string, string> = {
  used: "This link has already been used.",
  expired: "This link has expired. Ask your admin for a new one.",
  bad: "This link is not valid. Check that you copied all of it.",
};

export const joinHandlers = [
  http.get("*/v1/invites/:token/check", ({ params }) => {
    const t = String(params.token);
    if (MESSAGES[t]) return HttpResponse.json({ ok: false, company_name: null, group_name: null, message: MESSAGES[t] });
    return HttpResponse.json({ ok: true, company_name: "Northwind Labs", group_name: "Design", message: "This link is good." });
  }),
  http.post("*/v1/organisations/:org/join/code", () =>
    HttpResponse.json({ code: "NRTH-4F7K-92QX", command: "npx tokenheron join NRTH-4F7K-92QX", expires_at: new Date(Date.now() + 86_400_000).toISOString() }, { status: 201 })),
  http.get("*/v1/organisations/:org/connect-line", () =>
    HttpResponse.json({ command: "npx tokenheron join <code>", note: "Each person gets their own code on the join page after they accept their invite." })),
];
