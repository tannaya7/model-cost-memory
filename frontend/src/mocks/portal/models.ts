/** Mock answer for the Models screen, for the sample company "Northwind Labs". Group level only.
 *  Magic company ids: "empty", "error", "forbidden", "slow". */
import { delay, http, HttpResponse } from "msw";
import type { ModelMixOut, ModelMixRow } from "../../features/portal/models/types";

const OPUS = "claude-opus-5-5";
const SONNET = "claude-sonnet-5-5";
const HAIKU = "claude-haiku-5-5";

/** calls shares, and the share of money each model takes (the top model costs far more per call). */
const mix = (opus: number, sonnet: number, haiku: number, other = 0) => {
  const calls = { [OPUS]: opus, [SONNET]: sonnet, [HAIKU]: haiku, Other: other };
  const price = { [OPUS]: 20, [SONNET]: 10, [HAIKU]: 0.5, Other: 4 };
  const total = Object.entries(calls).reduce((a, [k, v]) => a + v * price[k as keyof typeof price], 0) || 1;
  return Object.entries(calls)
    .filter(([, v]) => v > 0)
    .map(([model, v]) => ({ model, share_of_calls: v, share_of_cost: Math.round(((v * price[model as keyof typeof price]) / total) * 100) / 100 }));
};

export const MIX_ROWS: ModelMixRow[] = [
  { group_id: "g-eng", group_name: "Engineering", status: "shown", models: mix(0.55, 0.35, 0.06, 0.04), nudge: "About 20% of Engineering's calls are short and use no tools. The top model is more than that kind of work needs. Saves about $150 a month." },
  { group_id: "g-product", group_name: "Product", status: "shown", models: mix(0.6, 0.3, 0.1), nudge: "About 58% of Product's calls are short writing jobs (under 800 words, no tool use). The top model is more than that kind of work needs. Saves about $410 a month." },
  { group_id: "g-design", group_name: "Design", status: "shown", models: mix(0.5, 0.4, 0.1), nudge: "About 30% of Design's calls are short and use no tools. A smaller model may do that work. Saves about $90 a month." },
  { group_id: "g-sales", group_name: "Sales", status: "shown", models: mix(0.1, 0.7, 0.2), nudge: null },
  { group_id: "g-finance", group_name: "Finance", status: "hidden_few", models: [], nudge: null },
];

export const modelHandlers = [
  http.get("*/v1/organisations/:org/models/mix", async ({ params, request }) => {
    const orgId = String(params.org);
    await delay(orgId === "slow" ? 4000 : 100);
    if (orgId === "error") return HttpResponse.json({ detail: "The server had a problem." }, { status: 500 });
    if (orgId === "forbidden") return HttpResponse.json({ detail: "Your role does not include this page." }, { status: 403 });
    const period = new URL(request.url).searchParams.get("period") ?? "30d";
    if (orgId === "empty") return HttpResponse.json({ period, rows: [] } satisfies ModelMixOut);
    return HttpResponse.json({ period, rows: MIX_ROWS } satisfies ModelMixOut);
  }),
];
