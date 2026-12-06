/** Heads-ups for the sample company, shaped like AlertsOut. Magic company ids: "empty", "error", "forbidden". */
import { delay, http, HttpResponse } from "msw";

const ago = (h: number) => new Date(Date.now() - h * 3_600_000).toISOString();
const row = (kind: string, group_id: string | null, group_name: string | null, title: string, why: string, severity: "act" | "look", at: string) =>
  ({ kind, group_id, message: `${title}. ${why}`, at, title, why, group_name, severity });
export const ALERTS_MOCK = [
  row("over_weekly_limit", "g-support", "Email help", "Email help went over its weekly plan limit", "Last week it used about 3.0 times the weekly limit set for it ($36). People may be slowed down or billed extra.", "act", ago(2)),
  row("over_weekly_limit", "g-eng", "Web core crew", "Web core crew keeps going over its weekly plan limit", "It reached the limit in 4 of the last 4 weeks, so heavy users may be slowed down or billed extra. A bigger plan fits better.", "act", ago(5)),
  row("plan_too_big", "g-product", "Roadmaps", "The plan for Roadmaps looks too big", "It pays for more than it uses: a cheaper plan could save about $400 a month. Estimate.", "look", ago(7)),
  row("team_spike", "g-eng", "Web core crew", "Use in Web core crew is well above its usual", "The last 3 days cost about $120 a day, about 3 times this group's usual $40 a day. Worth a look.", "look", ago(20)),
  row("spend_spike", "g-data", "Mobile crew", "Spending jumped in Mobile crew on Tuesday 03 November", "That day cost about $720 at list price, about 33 times a usual day ($22).", "look", ago(26)),
  { kind: "model_retiring", group_id: null, message: "A model is being shut down in a company project.", at: ago(70), title: "A model is being shut down in a company project", why: "Raised from the company's own usage records.", group_name: null, severity: "look" },
];

type Asleep = { kind: string; kind_label: string; group_id: string | null; group_name: string | null; until: string };
const asleep = new Map<string, Asleep[]>();
const muted = new Map<string, string[]>();
export const resetAlertsMock = () => (asleep.clear(), muted.clear());
const labelOf = (kind: string) => ALERTS_MOCK.find((a) => a.kind === kind)?.title.split(" in ")[0] ?? kind.replace(/_/g, " ");
const controls = (org: string) => ({
  snoozed: asleep.get(org) ?? [],
  muted_kinds: (muted.get(org) ?? []).map((kind) => ({ kind, kind_label: labelOf(kind) })),
});

export const alertsHandlers = [
  http.get("*/v1/organisations/:org/alerts", async ({ params }) => {
    const org = String(params.org);
    await delay(60);
    if (org === "error") return HttpResponse.json({ detail: "The server had a problem." }, { status: 500 });
    if (org === "forbidden") return HttpResponse.json({ detail: "Your role does not include this page." }, { status: 403 });
    const c = controls(org);
    const open = (org === "empty" ? [] : ALERTS_MOCK).filter((a) => !c.muted_kinds.some((m) => m.kind === a.kind) && !c.snoozed.some((s) => s.kind === a.kind && s.group_id === a.group_id));
    return HttpResponse.json({ alerts: open, open_count: open.length, ...c, can_manage: true });
  }),
  http.post("*/v1/organisations/:org/alerts/snooze", async ({ params, request }) => {
    const org = String(params.org);
    const b = (await request.json()) as { kind: string; group_id?: string | null; days: number };
    const hit = ALERTS_MOCK.find((a) => a.kind === b.kind && a.group_id === (b.group_id ?? null));
    const rows = (asleep.get(org) ?? []).filter((s) => !(s.kind === b.kind && s.group_id === (b.group_id ?? null)));
    rows.push({ kind: b.kind, kind_label: labelOf(b.kind), group_id: b.group_id ?? null, group_name: hit?.group_name ?? null, until: new Date(Date.now() + b.days * 86_400_000).toISOString() });
    asleep.set(org, rows);
    return HttpResponse.json(controls(org));
  }),
  http.post("*/v1/organisations/:org/alerts/mute", async ({ params, request }) => {
    const org = String(params.org);
    const b = (await request.json()) as { kind: string };
    muted.set(org, [...new Set([...(muted.get(org) ?? []), b.kind])]);
    return HttpResponse.json(controls(org));
  }),
  http.post("*/v1/organisations/:org/alerts/unmute", async ({ params, request }) => {
    const org = String(params.org);
    const b = (await request.json()) as { kind: string; group_id?: string | null };
    if (b.group_id) asleep.set(org, (asleep.get(org) ?? []).filter((s) => !(s.kind === b.kind && s.group_id === b.group_id)));
    else {
      muted.set(org, (muted.get(org) ?? []).filter((k) => k !== b.kind));
      asleep.set(org, (asleep.get(org) ?? []).filter((s) => s.kind !== b.kind));
    }
    return HttpResponse.json(controls(org));
  }),
];
