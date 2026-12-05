/** Typed stand-ins for the two sample-company routes (GET /v1/demo/personas, POST /v1/demo/session). They follow
 *  auth/portal_demo.py and portal_schemas.py. Every other write in the sample is refused with the message below. */
import { http, HttpResponse } from "msw";
import type { DemoPersonas, DemoStarted } from "../../features/portal/demo/demoApi";
import { isPersona } from "../../features/portal/demo/persona";

export const DEMO_SAMPLE_REFUSAL = "This is sample data, so nothing can be saved here.";

const personas: DemoPersonas = {
  company_name: "Northwind Labs",
  note: "Northwind Labs is made up. Everything here is sample data, and nothing can be saved.",
  personas: [
    { persona: "admin", title: "Explore as Admin", what_you_see: "The whole company: spending, plans, savings and the groups. Groups with too few people stay hidden." },
    { persona: "manager", title: "Explore as Manager", what_you_see: "Only the Support department. Groups with fewer than 5 people are hidden, and nothing outside the department shows." },
    { persona: "employee", title: "Explore as Employee", what_you_see: "Only your own use and your team's average. Nothing about anyone else." },
  ],
};

export const demoHandlers = [
  http.get("*/v1/demo/personas", () => HttpResponse.json(personas)),
  http.post("*/v1/demo/session", async ({ request }) => {
    const body = (await request.json().catch(() => ({}))) as { persona?: unknown };
    if (!isPersona(body.persona)) return HttpResponse.json({ detail: "Choose admin, manager or employee" }, { status: 422 });
    const out: DemoStarted = { persona: body.persona, expires_in_seconds: 7200, company_id: "northwind" };
    return HttpResponse.json(out);
  }),
];
