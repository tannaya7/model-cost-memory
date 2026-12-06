/** Settings answers for the sample company: privacy mode, email choices, plan prices and History.
 *  Magic company ids: "notready" (privacy and email choices answer "not built yet"), "error", "forbidden", "emptyhistory". */
import { delay, http, HttpResponse } from "msw";

import { isMockMode, storedPersona } from "../../features/portal/demo/persona";

type Mode = {
  mode: "protected" | "small"; min_group: number; notice_version: string; reaccept_needed: boolean; activated_at: string | null;
  pending_mode: "protected" | "small" | null; pending_min_group: number | null; still_to_accept: number | null;
  grace_days: number; starts_by: string | null; explanation: string; pending_note: string | null;
};
const EXPLAIN_PROTECTED = "Protected groups is on. A group's figures show only when 5 or more people count toward it. Figures are hidden when one person makes up more than 60 in 100, and held back for 14 days after anyone joins, leaves or moves.";
const modes = new Map<string, Mode>();
const accepted = new Set<string>();
/** Magic company ids: "mustaccept" asks every member to accept a new notice. In the no-server sample, "northwind" is waiting too. */
const waiting = (org: string) => org === "mustaccept" || (isMockMode() && org === "northwind");
const daysFromNow = (n: number) => new Date(Date.now() + n * 86_400_000).toISOString();
export const modeFor = (org: string): Mode => {
  if (!modes.has(org)) {
    const w = waiting(org);
    modes.set(org, {
      mode: "protected", min_group: 5, notice_version: w ? "company-notice-4-small" : "company-notice-4", reaccept_needed: false, activated_at: null,
      pending_mode: w ? "small" : null, pending_min_group: w ? 3 : null, still_to_accept: w ? 4 : null, grace_days: w ? 7 : 0, starts_by: w ? daysFromNow(6) : null,
      explanation: EXPLAIN_PROTECTED, pending_note: w ? "Protected groups keeps deciding every number until then." : null,
    });
  }
  return modes.get(org) as Mode;
};
export const noticeVersionFor = (org: string) => (modeFor(org).pending_mode === "small" ? "company-notice-4-small" : "company-notice-4");
/** Does this member still have to accept? In the no-server sample only the Employee persona is asked. */
export const mustAccept = (org: string): boolean => {
  if (!modeFor(org).pending_mode || accepted.has(org)) return false;
  if (org === "mustaccept") return true;
  const as = new URLSearchParams(typeof window === "undefined" ? "" : window.location.search).get("as") ?? storedPersona();
  return isMockMode() && org === "northwind" && as === "employee";
};
export const acceptNotice = (org: string) => { accepted.add(org); const m = modeFor(org); if (m.still_to_accept) m.still_to_accept -= 1; };
type Notif = { kinds: Array<{ kind: string; label: string; help: string; on: boolean }>; digest: "off" | "daily" | "weekly"; where: string; can_edit: boolean };
const KINDS: Array<[string, string, string]> = [
  ["spend_spike", "Spending jumped", "A group spent about three times a usual day on one day."],
  ["plan_too_small", "A plan looks too small", "A group's use is close to or above what its plan covers."],
  ["plan_too_big", "A plan looks too big", "A group pays for more than it uses, so a cheaper plan could save money."],
  ["over_weekly_limit", "Weekly plan limit passed", "A group went over its weekly plan limit, often or last week."],
  ["limit_used_up", "Weekly limit used up", "A group has used all of its weekly limit."],
  ["limit_running_low", "Weekly limit running low", "A group may use up its weekly limit before it resets."],
  ["budget", "Spending limit warning", "A project is close to the spending limit you set."],
  ["model_retiring", "A model is being shut down", "A model your tasks use is about to be shut down."],
];
const notifs = new Map<string, Notif>();
const notifFor = (org: string): Notif => {
  if (!notifs.has(org)) {
    notifs.set(org, { kinds: KINDS.map(([kind, label, help]) => ({ kind, label, help, on: true })), digest: "off", can_edit: true,
      where: "Heads-ups show in the app: on the Home page and on the Heads-ups page. Nothing is sent by email." });
  }
  return notifs.get(org) as Notif;
};
export const resetSettingsMock = () => (modes.clear(), notifs.clear(), accepted.clear());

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
    const b = (await request.json()) as { mode: "protected" | "small"; min_group?: number; grace_days?: number };
    const m = modeFor(org);
    if (b.mode === "protected") {
      Object.assign(m, { mode: "protected", min_group: 5, pending_mode: null, pending_min_group: null, still_to_accept: null, starts_by: null, pending_note: null, grace_days: 0, activated_at: new Date().toISOString(), explanation: EXPLAIN_PROTECTED });
    } else {
      const grace = b.grace_days ?? 0;
      Object.assign(m, { pending_mode: "small", pending_min_group: b.min_group ?? 3, still_to_accept: 4, grace_days: grace, starts_by: grace > 0 ? daysFromNow(grace) : null, pending_note: "Protected groups keeps deciding every number until then.", notice_version: "company-notice-4-small" });
    }
    return HttpResponse.json(m);
  }),
  http.get("*/v1/organisations/:org/notifications", async ({ params }) => (await gate(String(params.org))) ?? HttpResponse.json(notifFor(String(params.org)))),
  http.put("*/v1/organisations/:org/notifications", async ({ params, request }) => {
    const org = String(params.org);
    const blocked = await gate(org);
    if (blocked) return blocked;
    const b = (await request.json()) as { kinds?: Record<string, boolean>; digest?: Notif["digest"] };
    const n = notifFor(org);
    for (const k of n.kinds) if (b.kinds && k.kind in b.kinds) k.on = b.kinds[k.kind];
    if (b.digest) n.digest = b.digest;
    return HttpResponse.json(n);
  }),
  http.get("*/v1/organisations/:org/events", async ({ params }) => (await gate(String(params.org))) ?? HttpResponse.json(params.org === "emptyhistory" ? [] : EVENTS)),
  http.put("*/v1/plans/catalog", async ({ request }) => {
    const b = (await request.json()) as { plan_key: string; provider: string; name: string; seat_kind: string; fee_usd_month: number | null };
    return HttpResponse.json({ plan_id: `p-${b.plan_key}`, ...b, fee_note: null, allowance_source: "typed", source_label: "Typed by you", source_url: null, as_of: null, label: null, is_default: false });
  }),
];
