/** Heads-ups for the sample company, shaped like AlertsOut. Magic company ids: "empty", "error", "forbidden". */
import { delay, http, HttpResponse } from "msw";

const ago = (h: number) => new Date(Date.now() - h * 3_600_000).toISOString();
const row = (kind: string, group_id: string | null, group_name: string | null, title: string, why: string, severity: "act" | "look", at: string) =>
  ({ kind, group_id, message: `${title}. ${why}`, at, title, why, group_name, severity });
export const ALERTS_MOCK = [
  row("over_weekly_limit", "g-support", "Email help", "Email help went over its weekly plan limit", "Last week it used about 3.0 times the weekly limit set for it ($36). People may be slowed down or billed extra.", "act", ago(2)),
  row("over_weekly_limit", "g-eng", "Web core crew", "Web core crew keeps going over its weekly plan limit", "It reached the limit in 4 of the last 4 weeks, so heavy users may be slowed down or billed extra. A bigger plan fits better.", "act", ago(5)),
  row("plan_too_big", "g-product", "Roadmaps", "The plan for Roadmaps looks too big", "It pays for more than it uses: a cheaper plan could save about $400 a month. Estimate.", "look", ago(7)),
  row("spend_spike", "g-data", "Mobile crew", "Spending jumped in Mobile crew on Tuesday 03 November", "That day cost about $720 at list price, about 33 times a usual day ($22).", "look", ago(26)),
  { kind: "model_retiring", group_id: null, message: "A model is being shut down in a company project.", at: ago(70), title: "A model is being shut down in a company project", why: "Raised from the company's own usage records.", group_name: null, severity: "look" },
];

export const alertsHandlers = [
  http.get("*/v1/organisations/:org/alerts", async ({ params }) => {
    const org = String(params.org);
    await delay(60);
    if (org === "error") return HttpResponse.json({ detail: "The server had a problem." }, { status: 500 });
    if (org === "forbidden") return HttpResponse.json({ detail: "Your role does not include this page." }, { status: 403 });
    return HttpResponse.json({ alerts: org === "empty" ? [] : ALERTS_MOCK });
  }),
];
