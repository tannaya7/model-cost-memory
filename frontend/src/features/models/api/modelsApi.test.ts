import { afterEach, describe, expect, it, vi } from "vitest";
import { fetchAllModels } from "./modelsApi";

afterEach(() => vi.unstubAllGlobals());

const item = (model: string) => ({ model, model_version: model, provider: "p", status: "ACTIVE", price_in_per_mtok: 1, price_out_per_mtok: 2, source: "SYNC", first_seen_at: "2026-01-01T00:00:00Z", used_by_project: false });
const reply = (body: unknown) => new Response(JSON.stringify(body), { status: 200, headers: { "content-type": "application/json" } });

describe("reading the whole catalog for the tools that suggest other models", () => {
  it("follows the cursor through every page, in big pages, so no model is left out because of its name", async () => {
    const urls: string[] = [];
    vi.stubGlobal("fetch", vi.fn(async (url: string) => {
      urls.push(url);
      if (!url.includes("cursor=")) return reply({ items: [item("a"), item("b")], next_cursor: "c1", catalog: { note: "n" } });
      if (url.includes("cursor=c1")) return reply({ items: [item("c")], next_cursor: "c2" });
      return reply({ items: [item("z-last")], next_cursor: null });
    }));
    const all = await fetchAllModels();
    expect(all.items.map((m) => m.model)).toEqual(["a", "b", "c", "z-last"]);
    expect(all.next_cursor).toBeNull();
    expect((all as unknown as { catalog: { note: string } }).catalog.note).toBe("n"); // the page-level facts of the first page are kept
    expect(urls).toHaveLength(3);
    expect(urls.every((u) => u.includes("limit=500"))).toBe(true);
  });

  it("stops at the page limit instead of looping for ever, and handles a catalog that fits in one page", async () => {
    let calls = 0;
    vi.stubGlobal("fetch", vi.fn(async () => { calls++; return reply({ items: [item(`m${calls}`)], next_cursor: "again" }); }));
    const capped = await fetchAllModels({}, 3);
    expect(calls).toBe(3);
    expect(capped.items).toHaveLength(3);
    vi.stubGlobal("fetch", vi.fn(async () => reply({ items: [item("only")], next_cursor: null })));
    expect((await fetchAllModels()).items.map((m) => m.model)).toEqual(["only"]);
  });
});
