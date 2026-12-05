import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, apiFetch, setActiveProject, setApiKey } from "./apiFetch";

afterEach(() => {
  vi.unstubAllGlobals();
});

function respond(status: number, body: string, contentType = "application/json") {
  const fetch = vi.fn(async () => new Response(body || null, { status, headers: { "content-type": contentType } }));
  vi.stubGlobal("fetch", fetch);
  return fetch;
}

describe("apiFetch", () => {
  it("sends the saved project key and the active project", async () => {
    const fetch = respond(200, "[]");
    setApiKey("th_live_abc");
    setActiveProject("acme-1234");
    await apiFetch("/v1/jobs");
    const headers = new Headers((fetch.mock.calls[0] as unknown as [string, RequestInit])[1].headers);
    expect(headers.get("X-API-Key")).toBe("th_live_abc");
    expect(headers.get("X-Project-Id")).toBe("acme-1234");
  });

  it("forgets a remembered project that is not this account's and asks again once, without it", async () => {
    setActiveProject("gone-9999");
    const fetch = vi.fn()
      .mockResolvedValueOnce(new Response(JSON.stringify({ detail: "No such project among yours" }), { status: 404, headers: { "content-type": "application/json" } }))
      .mockResolvedValueOnce(new Response("[]", { status: 200, headers: { "content-type": "application/json" } }));
    vi.stubGlobal("fetch", fetch);
    await expect(apiFetch("/v1/jobs")).resolves.toEqual([]);
    expect(fetch).toHaveBeenCalledTimes(2);
    expect(new Headers((fetch.mock.calls[1] as unknown as [string, RequestInit])[1].headers).get("X-Project-Id")).toBeNull();
    expect(localStorage.getItem("mcm_project_id") ?? "").toBe("");
  });

  it("does not retry when the page named the project itself", async () => {
    const fetch = respond(404, JSON.stringify({ detail: "No such project among yours" }));
    await expect(apiFetch("/v1/jobs", { headers: { "X-Project-Id": "other-1" } })).rejects.toMatchObject({ status: 404 });
    expect(fetch).toHaveBeenCalledTimes(1);
  });

  it("returns null for an empty 204 answer", async () => {
    respond(204, "");
    await expect(apiFetch("/v1/provider-key", { method: "DELETE" })).resolves.toBeNull();
  });

  it("turns a validation error list into one readable message", async () => {
    respond(422, JSON.stringify({
      detail: [
        { loc: ["body", "name"], msg: "Value error, name is required" },
        { loc: ["body", "cap"], msg: "Input should be at most 500" },
      ],
    }));
    await expect(apiFetch("/v1/jobs", { method: "POST", body: "{}" })).rejects.toMatchObject({
      status: 422,
      message: "name is required; Input should be at most 500",
    });
  });

  it("refuses an HTML page where data was expected", async () => {
    respond(200, "<!doctype html><html></html>", "text/html");
    const err = await apiFetch("/v1/jobs").catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect((err as ApiError).message).toMatch(/web page instead of data/);
  });
});
