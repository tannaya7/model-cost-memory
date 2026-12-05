import { apiFetch } from "../../../shared/api/apiFetch";
import type { Model, ModelPage } from "../../../shared/api/types";

export interface FetchModelsParams {
  status?: string;
  used?: boolean;
  q?: string;
  limit?: number;
  cursor?: string;
}

export async function fetchModels(params: FetchModelsParams = {}): Promise<ModelPage> {
  const search = new URLSearchParams();
  if (params.status && params.status !== "ALL") search.set("status", params.status);
  if (params.used !== undefined) search.set("used", String(params.used));
  if (params.q) search.set("q", params.q);
  if (params.limit) search.set("limit", String(params.limit));
  if (params.cursor) search.set("cursor", params.cursor);

  const query = search.toString();
  return apiFetch<ModelPage>(query ? `/v1/models?${query}` : "/v1/models");
}

/** Every page of the catalog in one list. For the tools that suggest other models (Smart compare and the questions): they must see the
 *  whole catalog, never just the first 100 names in alphabetical order. A handful of large pages, followed by their cursors. */
export async function fetchAllModels(params: Omit<FetchModelsParams, "cursor" | "limit"> = {}, maxPages = 10): Promise<ModelPage> {
  const items: Model[] = [];
  let first: ModelPage | undefined;
  let cursor: string | undefined;
  for (let i = 0; i < maxPages; i++) {
    const page = await fetchModels({ ...params, limit: 500, cursor });
    first ??= page;
    items.push(...page.items);
    if (!page.next_cursor) break;
    cursor = page.next_cursor;
  }
  return { ...(first as ModelPage), items, next_cursor: null };
}
