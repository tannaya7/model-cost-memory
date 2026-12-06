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
type Dom = { domain_id: string; domain: string; verified: boolean; auto_join_enabled: boolean; landing_group_id: string | null; landing_group_name: string | null;
  txt_name: string; txt_value: string; txt_line: string; note: string | null };
const GROUPS = [{ group_id: "g-platform", name: "Platform" }, { group_id: "g-sales", name: "Sales" }];
const domains = new Map<string, Dom[]>();
const domsFor = (org: string): Dom[] => {
  if (!domains.has(org)) domains.set(org, [{ domain_id: "d1", domain: "northwind.example", verified: false, auto_join_enabled: false, landing_group_id: null, landing_group_name: null,
    txt_name: "_tokenheron.northwind.example", txt_value: "tokenheron-verify=3f9a1c7e5b2d4a60", txt_line: "_tokenheron.northwind.example  TXT  tokenheron-verify=3f9a1c7e5b2d4a60", note: null }]);
  return domains.get(org) as Dom[];
};
const FREE_NOTE = "Free email services such as Gmail, Outlook and Yahoo cannot be used: anyone in the world can get an address there.";
const group = (id: string | null) => GROUPS.find((g) => g.group_id === id) ?? null;
type Chat = { connected: boolean; service: "slack" | "teams" | null; service_name: string | null; address_ending: string | null; last_post_failed: string | null; failed_in_a_row: number; last_ok_at: string | null; help: string };
const chats = new Map<string, Chat>();
const CHAT_HELP = "Paste an incoming-webhook address from Slack or Microsoft Teams. When a heads-up that is switched on appears, a short message with the group name and the plain sentence is posted there. It never contains a person, a prompt or an email.";
const chatOut = (org: string): Chat => chats.get(org) ?? { connected: false, service: null, service_name: null, address_ending: null, last_post_failed: null, failed_in_a_row: 0, last_ok_at: null, help: CHAT_HELP };
export const resetSettingsMock = () => (modes.clear(), notifs.clear(), accepted.clear(), domains.clear(), chats.clear());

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
  http.get("*/v1/organisations/:org/notifications/chat", async ({ params }) => (await gate(String(params.org))) ?? HttpResponse.json(chatOut(String(params.org)))),
  http.put("*/v1/organisations/:org/notifications/chat", async ({ params, request }) => {
    const org = String(params.org);
    const b = (await request.json()) as { url: string };
    const kind = /^https:\/\/hooks\.slack\.com\/services\/[^/]+\/[^/]+\/[^/]+$/.test(b.url.trim()) ? "slack" : /^https:\/\/[^./]+\.(webhook\.office|logic\.azure)\.com\//.test(b.url.trim()) ? "teams" : null;
    if (!kind) return HttpResponse.json({ detail: "Only Slack (hooks.slack.com) and Microsoft Teams (webhook.office.com or logic.azure.com) addresses are allowed." }, { status: 422 });
    chats.set(org, { ...chatOut(org), connected: true, service: kind, service_name: kind === "slack" ? "Slack" : "Microsoft Teams", address_ending: b.url.trim().slice(-4), last_post_failed: null, failed_in_a_row: 0 });
    return HttpResponse.json(chatOut(org));
  }),
  http.post("*/v1/organisations/:org/notifications/chat/test", ({ params }) => {
    const org = String(params.org);
    if (!chatOut(org).connected) return HttpResponse.json({ detail: "Connect Slack or Teams first." }, { status: 409 });
    chats.set(org, { ...chatOut(org), last_post_failed: null, failed_in_a_row: 0, last_ok_at: new Date().toISOString() });
    return HttpResponse.json({ ok: true, message: "Test message sent. Look in your channel.", channel: chatOut(org) });
  }),
  http.delete("*/v1/organisations/:org/notifications/chat", ({ params }) => (chats.delete(String(params.org)), HttpResponse.json(chatOut(String(params.org))))),
  http.get("*/v1/organisations/:org/domains", async ({ params }) => (await gate(String(params.org))) ?? HttpResponse.json({ domains: domsFor(String(params.org)), groups: GROUPS, free_mail_note: FREE_NOTE,
    joins_as: "Employee: sees only their own use. They land in the group you choose, or unassigned." })),
  http.post("*/v1/organisations/:org/domains", async ({ params, request }) => {
    const list = domsFor(String(params.org));
    const raw = String(((await request.json()) as { domain: string }).domain).trim().toLowerCase();
    if (/^(gmail|outlook|yahoo|hotmail|icloud)\./.test(raw.replace(/^.*@/, ""))) return HttpResponse.json({ detail: FREE_NOTE }, { status: 422 });
    const d: Dom = { domain_id: `d${list.length + 1}`, domain: raw, verified: false, auto_join_enabled: false, landing_group_id: null, landing_group_name: null,
      txt_name: `_tokenheron.${raw}`, txt_value: "tokenheron-verify=abc123", txt_line: `_tokenheron.${raw}  TXT  tokenheron-verify=abc123`, note: null };
    list.push(d);
    return HttpResponse.json(d, { status: 201 });
  }),
  http.post("*/v1/organisations/:org/domains/:id/verify", ({ params }) => {
    const d = domsFor(String(params.org)).find((x) => x.domain_id === params.id);
    if (!d) return HttpResponse.json({ detail: "No such domain in this company" }, { status: 404 });
    if (d.domain.startsWith("proven")) d.verified = true;
    else d.note = "We could not find the line yet. DNS changes can take a few minutes (sometimes longer). Check it was added exactly as shown, then press Check again.";
    return HttpResponse.json(d);
  }),
  http.put("*/v1/organisations/:org/domains/:id/auto-join", async ({ params, request }) => {
    const d = domsFor(String(params.org)).find((x) => x.domain_id === params.id);
    if (!d) return HttpResponse.json({ detail: "No such domain in this company" }, { status: 404 });
    const b = (await request.json()) as { enabled: boolean; landing_group_id: string | null };
    if (b.enabled && !d.verified) return HttpResponse.json({ detail: "Prove the domain first (add the line to your DNS and press Check)." }, { status: 409 });
    Object.assign(d, { auto_join_enabled: b.enabled, landing_group_id: b.landing_group_id, landing_group_name: group(b.landing_group_id)?.name ?? null });
    return HttpResponse.json(d);
  }),
  http.delete("*/v1/organisations/:org/domains/:id", ({ params }) => {
    domains.set(String(params.org), domsFor(String(params.org)).filter((x) => x.domain_id !== params.id));
    return new HttpResponse(null, { status: 204 });
  }),
  http.get("*/v1/organisations/:org/events", async ({ params }) => (await gate(String(params.org))) ?? HttpResponse.json(params.org === "emptyhistory" ? [] : EVENTS)),
  http.put("*/v1/plans/catalog", async ({ request }) => {
    const b = (await request.json()) as { plan_key: string; provider: string; name: string; seat_kind: string; fee_usd_month: number | null };
    return HttpResponse.json({ plan_id: `p-${b.plan_key}`, ...b, fee_note: null, allowance_source: "typed", source_label: "Typed by you", source_url: null, as_of: null, label: null, is_default: false });
  }),
];
