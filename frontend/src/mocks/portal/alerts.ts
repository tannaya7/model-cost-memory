/** Heads-ups for the sample company, shaped like AlertsOut. Magic company ids: "empty", "error", "forbidden". */
import { delay, http, HttpResponse } from "msw";

const ago = (h: number) => new Date(Date.now() - h * 3_600_000).toISOString();
export const ALERTS_MOCK = [
  { kind: "limit_used_up", group_id: "g-support", message: "Plan limit used up: Support has used all of its weekly limit.", at: ago(2) },
  { kind: "limit_running_low", group_id: "g-eng", message: "Plan limit running low: Engineering may use up its weekly limit before it resets.", at: ago(5) },
  { kind: "token_burst", group_id: "g-data", message: "Use is rising fast in Data.", at: ago(26) },
  { kind: "model_retiring", group_id: null, message: "A model is being shut down in a company project.", at: ago(70) },
  { kind: "call_outlier", group_id: "g-sales", message: "One very large call in Sales.", at: ago(120) },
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
