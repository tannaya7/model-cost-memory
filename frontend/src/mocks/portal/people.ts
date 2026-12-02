/** People, invites, managers and the keys banner for the sample company "Northwind Labs", shaped like the existing /members and /invites
 *  routes and auth/portal_schemas.py. Emails end in example.invalid. State is kept in memory so changes show; resetPeopleMock() puts it back.
 *  Magic company ids: "empty" (only the owner), "error" (the lists fail), "forbidden" (403), "nokeys" (no keys to review). */
import { delay, http, HttpResponse } from "msw";
import type { InviteRow, KeysToReview, ManagerRow, Member } from "../../features/portal/people/types";

const day = 86_400_000;
const iso = (offsetDays: number) => new Date(Date.now() + offsetDays * day).toISOString();

const MEMBERS: Member[] = [
  { user_id: "u-priya", name: "Priya Shah", email: "priya@northwind.example.invalid", role: "owner", joined_at: iso(-200), team_id: null, team_name: null, connected: true },
  { user_id: "u-ana", name: "Ana Pires", email: "ana@northwind.example.invalid", role: "member", joined_at: iso(-90), team_id: "g-platform", team_name: "Platform", connected: true },
  { user_id: "u-ben", name: "Ben Ito", email: "ben@northwind.example.invalid", role: "member", joined_at: iso(-60), team_id: "g-support", team_name: "Support", connected: false },
  { user_id: "u-cleo", name: null, email: "cleo@northwind.example.invalid", role: "member", joined_at: iso(-30), team_id: null, team_name: null, connected: false },
  { user_id: "u-dan", name: "Dan Okafor", email: "dan@northwind.example.invalid", role: "admin", joined_at: iso(-120), team_id: null, team_name: null, connected: true },
  { user_id: "u-eva", name: "Eva Lind", email: "eva@northwind.example.invalid", role: "viewer", joined_at: iso(-10), team_id: null, team_name: null, connected: false },
];
const INVITES: InviteRow[] = [
  { invite_id: "i-zoe", email: "zoe@northwind.example.invalid", role: "member", state: "pending", created_at: iso(-2), expires_at: iso(5), group_name: "Design" },
  { invite_id: "i-old", email: "old@northwind.example.invalid", role: "member", state: "expired", created_at: iso(-9), expires_at: iso(-2), group_name: "Sales" },
  { invite_id: "i-sam", email: "sam@northwind.example.invalid", role: "member", state: "used", created_at: iso(-3), expires_at: iso(4), group_name: "Platform" },
  { invite_id: "i-lost", email: "lost@northwind.example.invalid", role: "viewer", state: "pending", created_at: iso(-4), expires_at: iso(3), group_name: null },
];
const MANAGERS: ManagerRow[] = [{ user_id: "u-ben", name: "Ben Ito", group_id: "g-support", group_name: "Support" }];
const KEYS: KeysToReview[] = [{ event_id: "k1", at: iso(-3), reason: "removed", person: "Mo Larsen", projects: [{ project_id: "p-chatbot", name: "Support chatbot" }, { project_id: "p-batch", name: "Nightly batch" }] }];

let members = structuredClone(MEMBERS);
let invites = structuredClone(INVITES);
let managers = structuredClone(MANAGERS);
let counter = 0;
/** Invite ids whose link can no longer be shown (an older invite). */
export const LOST_LINK_IDS = new Set(["i-lost"]);
export const resetPeopleMock = () => { LOST_LINK_IDS.clear(); LOST_LINK_IDS.add("i-lost"); members = structuredClone(MEMBERS); invites = structuredClone(INVITES); managers = structuredClone(MANAGERS); counter = 0; };

const link = (id: string) => `/join/token-${id}-${counter}`;
const guard = async (org: string) => {
  if (org === "slow") await delay(400);
  if (org === "forbidden") return HttpResponse.json({ detail: "No." }, { status: 403 });
  if (org === "error") return HttpResponse.json({ detail: "Broken" }, { status: 500 });
  return null;
};
const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/;

export const peopleHandlers = [
  http.get("*/v1/organisations/:org/members", async ({ params }) => (await guard(String(params.org))) ?? HttpResponse.json(params.org === "empty" ? members.slice(0, 1) : members)),
  http.patch("*/v1/organisations/:org/members/:user", async ({ params, request }) => {
    const body = (await request.json()) as { role: Member["role"] };
    const m = members.find((x) => x.user_id === params.user);
    if (!m) return HttpResponse.json({ detail: "Not found" }, { status: 404 });
    m.role = body.role;
    return HttpResponse.json(m);
  }),
  http.put("*/v1/organisations/:org/members/:user/team", async ({ params, request }) => {
    const body = (await request.json()) as { team_id: string | null };
    const m = members.find((x) => x.user_id === params.user);
    if (m) { m.team_id = body.team_id; m.team_name = body.team_id; }
    return HttpResponse.json({ team_id: body.team_id });
  }),
  http.post("*/v1/organisations/:org/members/:user/departure", ({ params }) => {
    members = members.filter((x) => x.user_id !== params.user);
    return HttpResponse.json({ new_keys: [] });
  }),
  http.get("*/v1/organisations/:org/managers", async ({ params }) => (await guard(String(params.org))) ?? HttpResponse.json(managers)),
  http.post("*/v1/organisations/:org/managers", async ({ request }) => {
    const b = (await request.json()) as { user_id: string; group_id: string };
    const row: ManagerRow = { user_id: b.user_id, name: members.find((m) => m.user_id === b.user_id)?.name ?? null, group_id: b.group_id, group_name: b.group_id };
    managers.push(row);
    return HttpResponse.json(row, { status: 201 });
  }),
  http.put("*/v1/organisations/:org/managers/:user", async ({ params, request }) => {
    const b = (await request.json()) as { group_id: string };
    managers = managers.map((m) => (m.user_id === params.user ? { ...m, group_id: b.group_id, group_name: b.group_id } : m));
    return HttpResponse.json(managers.find((m) => m.user_id === params.user));
  }),
  http.delete("*/v1/organisations/:org/managers/:user", ({ params }) => {
    managers = managers.filter((m) => m.user_id !== params.user);
    return new HttpResponse(null, { status: 204 });
  }),
  http.get("*/v1/organisations/:org/keys-to-review", async ({ params }) => (await guard(String(params.org))) ?? HttpResponse.json(params.org === "nokeys" ? [] : KEYS)),
  http.get("*/v1/organisations/:org/invites", async ({ params }) => (await guard(String(params.org))) ?? HttpResponse.json(params.org === "empty" ? [] : invites)),
  http.delete("*/v1/organisations/:org/invites/:id", ({ params }) => {
    invites = invites.map((i) => (i.invite_id === params.id ? { ...i, state: "withdrawn" as const } : i));
    return new HttpResponse(null, { status: 204 });
  }),
  http.get("*/v1/organisations/:org/invites/:id/link", ({ params }) => {
    const id = String(params.id);
    const inv = invites.find((i) => i.invite_id === id);
    return HttpResponse.json({ link: LOST_LINK_IDS.has(id) || !inv ? null : link(id), expires_at: inv?.expires_at ?? null });
  }),
  http.post("*/v1/organisations/:org/invites/:id/refresh", ({ params }) => {
    const id = String(params.id);
    counter += 1;
    LOST_LINK_IDS.delete(id);
    invites = invites.map((i) => (i.invite_id === id ? { ...i, state: "pending" as const, expires_at: iso(7) } : i));
    return HttpResponse.json({ link: link(id), expires_at: iso(7) });
  }),
  /** Row numbers are 1-based positions in the rows that were sent. */
  http.post("*/v1/organisations/:org/invites/bulk", async ({ request }) => {
    const dry = new URL(request.url).searchParams.get("dry_run") === "true";
    const body = (await request.json()) as { rows: Array<{ email: string; role: string; group_id: string | null }> };
    const known = new Set([...members.map((m) => m.email), ...invites.filter((i) => i.state === "pending").map((i) => i.email)]);
    const results = body.rows.map((r, i) => {
      const email = r.email.toLowerCase();
      let result: "invited" | "already_invited" | "already_member" | "bad_email" = "invited";
      if (!EMAIL.test(email)) result = "bad_email";
      else if (members.some((m) => m.email === email)) result = "already_member";
      else if (known.has(email)) result = "already_invited";
      const out: { row: number; result: typeof result; message: string; invite_id?: string; link?: string } = { row: i + 1, result, message: result };
      if (result === "invited" && !dry) {
        counter += 1;
        const id = `i-new-${counter}`;
        invites.push({ invite_id: id, email, role: r.role as InviteRow["role"], state: "pending", created_at: iso(0), expires_at: iso(7), group_name: r.group_id });
        out.invite_id = id;
        out.link = link(id);
      }
      return out;
    });
    return HttpResponse.json({ dry_run: dry, results });
  }),
];
