/** Settings answers for the sample company: privacy mode, email choices, plan prices and History.
 *  Magic company ids: "notready" (privacy and email choices answer "not built yet"), "error", "forbidden", "emptyhistory". */
import { delay, http, HttpResponse } from "msw";

type Mode = { mode: "protected" | "small"; min_group: number; notice_version: string; reaccept_needed: boolean; activated_at: string | null };
const modes = new Map<string, Mode>();
const modeFor = (org: string): Mode => {
  if (!modes.has(org)) modes.set(org, { mode: "protected", min_group: 5, notice_version: "company-notice-4", reaccept_needed: false, activated_at: null });
  return modes.get(org) as Mode;
};
const notifs = new Map<string, { email_alerts: boolean; weekly_summary: boolean; limit_warnings: boolean }>();
const notifFor = (org: string) => {
  if (!notifs.has(org)) notifs.set(org, { email_alerts: true, weekly_summary: true, limit_warnings: true });
  return notifs.get(org) as { email_alerts: boolean; weekly_summary: boolean; limit_warnings: boolean };
};
export const resetSettingsMock = () => (modes.clear(), notifs.clear());

const at = (h: number) => new Date(Date.now() - h * 3_600_000).toISOString();
const EVENTS = [
  { event_id: "e1", action: "export.breakdown", actor: "Priya", at: at(2), target: "Breakdown by team", detail: {} },
  { event_id: "e2", action: "tree.edit", actor: "Priya", at: at(5), target: "Product", detail: {} },
  { event_id: "e3", action: "invite.create", actor: "Priya", at: at(28), target: null, detail: {} },
  { event_id: "e4", action: "role.change", actor: "Sam", at: at(50), target: "Zoe", detail: {} },
];

const gate = async (org: string) => {
  await delay(60);
  if (org === "error") return HttpResponse.json({ detail: "The server had a problem." }, { status: 500 });
  if (org === "forbidden") return HttpResponse.json({ detail: "Your role does not include this page." }, { status: 403 });
  if (org === "notready") return HttpResponse.json({ detail: "This part is not built yet." }, { status: 501 });
  return null;
};

export const settingsHandlers = [
  http.get("*/v1/organisations/:org/privacy", async ({ params }) => (await gate(String(params.org))) ?? HttpResponse.json(modeFor(String(params.org)))),
  http.put("*/v1/organisations/:org/privacy", async ({ params, request }) => {
    const org = String(params.org);
    const blocked = await gate(org);
    if (blocked) return blocked;
    const b = (await request.json()) as { mode: "protected" | "small"; min_group?: number };
    const m = modeFor(org);
    m.mode = b.mode;
    m.min_group = b.mode === "small" ? b.min_group ?? 3 : 5;
    m.reaccept_needed = b.mode === "small";
    m.activated_at = new Date().toISOString();
    return HttpResponse.json(m);
  }),
  http.get("*/v1/organisations/:org/notifications", async ({ params }) => (await gate(String(params.org))) ?? HttpResponse.json(notifFor(String(params.org)))),
  http.put("*/v1/organisations/:org/notifications", async ({ params, request }) => {
    const org = String(params.org);
    const blocked = await gate(org);
    if (blocked) return blocked;
    Object.assign(notifFor(org), await request.json());
    return HttpResponse.json(notifFor(org));
  }),
  http.get("*/v1/organisations/:org/events", async ({ params }) => (await gate(String(params.org))) ?? HttpResponse.json(params.org === "emptyhistory" ? [] : EVENTS)),
  http.put("*/v1/plans/catalog", async ({ request }) => {
    const b = (await request.json()) as { plan_key: string; provider: string; name: string; seat_kind: string; fee_usd_month: number | null };
    return HttpResponse.json({ plan_id: `p-${b.plan_key}`, ...b, fee_note: null, allowance_source: "typed", source_label: "Typed by you", source_url: null, as_of: null, label: null, is_default: false });
  }),
];
