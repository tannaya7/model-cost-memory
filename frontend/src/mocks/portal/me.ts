/** Your own view for the sample company. Only the signed-in person's own numbers.
 *  Magic company ids: "empty" (no calls yet), "small" (team too small for the band), "nogroup", "error", "forbidden". */
import { delay, http, HttpResponse } from "msw";
import type { MyTeamAnswer, MyUsage } from "../../features/portal/me/types";
import { acceptNotice, modeFor, mustAccept, noticeVersionFor } from "./settings";

const DAYS: Record<string, number> = { "7d": 7, "30d": 30, "90d": 90, this_month: 17, last_month: 30 };
const wobble = (i: number) => {
  const x = Math.sin(i * 12.9898 + 4.1) * 43758.5453;
  return x - Math.floor(x);
};

export function buildMyUsage(org: string, period: string, now = new Date()): MyUsage {
  const days = DAYS[period] ?? 30;
  if (org === "empty") return { period, series: [], models: [], tips: ["No calls yet. Run the setup line from your admin, and your numbers show here within a minute."], group_average_band: null };
  const series = Array.from({ length: days }, (_, k) => {
    const i = days - 1 - k;
    const d = new Date(now.getTime() - (i + 1) * 86_400_000);
    const weekend = d.getUTCDay() === 0 || d.getUTCDay() === 6;
    const calls = Math.round((weekend ? 8 : 60) * (0.7 + wobble(i) * 0.6));
    return { start: d.toISOString().slice(0, 10), calls, tokens: calls * 1800, cost_usd: Math.round(calls * 0.034 * 100) / 100 };
  });
  return {
    period,
    series,
    models: [
      { model: "claude-opus-5-5", share_of_calls: 0.71, share_of_cost: 0.9 },
      { model: "claude-sonnet-5-5", share_of_calls: 0.22, share_of_cost: 0.09 },
      { model: "claude-haiku-5-5", share_of_calls: 0.07, share_of_cost: 0.01 },
    ],
    tips: ["62% of your calls are short. A smaller model would do these for about $28 less a month. Try it on a few real tasks first."],
    group_average_band: org === "small" || org === "nogroup" ? null : "a little below your group's usual use",
  };
}

const teams = new Map<string, MyTeamAnswer>();
const teamFor = (org: string): MyTeamAnswer => {
  if (!teams.has(org)) {
    teams.set(org, org === "nogroup"
      ? { team_id: null, team_name: null, share_usage: false, projects: [{ project_id: "p1", name: "My side project", counted: false }] }
      : { team_id: "g-eng", team_name: "Engineering", share_usage: false, projects: [{ project_id: "p1", name: "My side project", counted: false }, { project_id: "p2", name: "Weekend experiments", counted: false }] });
  }
  return teams.get(org) as MyTeamAnswer;
};
export const resetMeMock = () => teams.clear();

const gate = async (org: string) => {
  await delay(org === "slow" ? 4000 : 60);
  if (org === "error") return HttpResponse.json({ detail: "The server had a problem." }, { status: 500 });
  if (org === "forbidden") return HttpResponse.json({ detail: "Your role does not include this page." }, { status: 403 });
  return null;
};

export const meHandlers = [
  http.get("*/v1/organisations/:org/me/usage", async ({ params, request }) => {
    const org = String(params.org);
    return (await gate(org)) ?? HttpResponse.json(buildMyUsage(org, new URL(request.url).searchParams.get("period") ?? "30d"));
  }),
  http.get("*/v1/organisations/:org/me/team", async ({ params }) => HttpResponse.json(teamFor(String(params.org)))),
  http.put("*/v1/organisations/:org/me/projects/:project/team-count", async ({ params, request }) => {
    const t = teamFor(String(params.org));
    const body = (await request.json()) as { count: boolean };
    t.projects = t.projects.map((p) => (p.project_id === params.project ? { ...p, counted: body.count } : p));
    t.share_usage = t.projects.some((p) => p.counted);
    return HttpResponse.json(t);
  }),
  http.get("*/v1/organisations/:org/privacy/acknowledgement-status", async ({ params }) => {
    const org = String(params.org);
    const must = mustAccept(org);
    return HttpResponse.json({ must_accept: must, notice_version: noticeVersionFor(org), change_pending: Boolean(modeFor(org).pending_mode), starts_by: modeFor(org).starts_by,
      message: must ? "Your company asked to change its privacy rules. Read the new notice and accept it." : "Nothing to accept right now." });
  }),
  http.post("*/v1/organisations/:org/notice/ack", async ({ params }) => {
    acceptNotice(String(params.org));
    return HttpResponse.json({ ok: true });
  }),
  http.get("*/v1/organisations/:org/notice", async ({ params }) =>
    HttpResponse.json({ version: noticeVersionFor(String(params.org)), min_group_size: modeFor(String(params.org)).min_group, acknowledged: !mustAccept(String(params.org)),
      acknowledged_at: mustAccept(String(params.org)) ? null : new Date(Date.now() - 86_400_000).toISOString(), required_for_access: mustAccept(String(params.org)),
      status_counts: { acknowledged: 76, members: 80 }, sections: [
      { heading: "What is counted", body: ["How many AI calls were made, which model, and the price at list."] },
      { heading: "What is never seen", body: ["What people type and what the AI answers. Your own numbers are shown only to you."] },
    ] })),
  http.post("*/v1/organisations/:org/leave", async () => new HttpResponse(null, { status: 204 })),
];
