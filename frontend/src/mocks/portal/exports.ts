/** The breakdown spreadsheet for the sample company: group names, spend and calls. No person fields. */
import { http, HttpResponse } from "msw";

export const exportsHandlers = [
  http.get("*/v1/organisations/:org/breakdown/export.csv", ({ params, request }) => {
    if (params.org === "forbidden") return HttpResponse.json({ detail: "Your role does not include this page." }, { status: 403 });
    const by = new URL(request.url).searchParams.get("by") ?? "team";
    const body = `group,spend_usd,calls\nEngineering,4100,52000\nSupport,2300,31000\nDesign,Hidden,Hidden\n`;
    return new HttpResponse(body, { status: 200, headers: { "content-type": "text/csv", "content-disposition": `attachment; filename="breakdown-by-${by}.csv"`, "x-export-rows": "3", "x-export-neutralized": "0" } });
  }),
];
