/** Group types come from the generated contract (contract/openapi.json). */
import type { components } from "../../../shared/api/generated";

export type CallGroup = components["schemas"]["CallGroupOut"];
export type GroupStatus = CallGroup["status"];
export type GroupNameResult = components["schemas"]["GroupNamed"];
export type GroupList = components["schemas"]["CallGroupList"];

/** Either a new AI task (the server makes the code name like POST /v1/jobs) or an existing one: exactly one of the two. */
export type GroupNameRequest = { name: string; description?: string | null } | { existing_job: string };
