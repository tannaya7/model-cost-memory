/** The wizard's own answers (start a company, save the layout, who has connected) plus, in one list, the People and Join answers
 *  of the same lane: `lane3dHandlers` is the one thing mocks/portal/index.ts imports. The layout, plan list and accounts come from the
 *  tree and advisor mocks. Magic company names: "Taken" answers 409 (the name is taken). */
import { http, HttpResponse } from "msw";
import type { OnboardingOutRow } from "../../features/portal/people/types";
import { joinHandlers } from "./join";
import { peopleHandlers } from "./people";

let calls = 0;
/** Northwind's setup progress: Tech all connected, Product partly, Design (a small group) only yes or no. */
export const ONBOARDING: OnboardingOutRow[] = [
  { group_id: "g-eng", group_name: "Engineering", invited: "all", joined: "all", connected: "all", invited_count: 8, joined_count: 8, connected_count: 7 },
  { group_id: "g-support", group_name: "Support", invited: "all", joined: "some", connected: "some", invited_count: 5, joined_count: 4, connected_count: 2 },
  { group_id: "g-design", group_name: "Design", invited: "some", joined: "none", connected: "none" },
];

export const wizardHandlers = [
  http.post("*/v1/organisations", async ({ request }) => {
    const body = (await request.json()) as { name: string };
    if (/^taken$/i.test(body.name.trim())) return HttpResponse.json({ detail: "That name is already used." }, { status: 409 });
    calls += 1;
    return HttpResponse.json({ org_id: `org-new-${calls}`, name: body.name, role: "owner" }, { status: 201 });
  }),
  http.post("*/v1/organisations/:org/tree", async ({ request }) => {
    const body = (await request.json()) as { groups: Array<{ ref: string }> };
    return HttpResponse.json({ created: Object.fromEntries(body.groups.map((g, i) => [g.ref, `made-${i}`])), groups: [] }, { status: 201 });
  }),
  http.get("*/v1/organisations/:org/onboarding/status", ({ params }) => (params.org === "empty" ? HttpResponse.json({ groups: [] }) : HttpResponse.json({ groups: ONBOARDING }))),
];

export const lane3dHandlers = [...wizardHandlers, ...peopleHandlers, ...joinHandlers];
