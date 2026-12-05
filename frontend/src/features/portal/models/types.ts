/** Shapes of the model mix answer, matching src/agent_memory/auth/portal_schemas.py (ModelMixOut). */
import type { PublishStatus } from "../advisor/types";

export type ModelShare = { model: string; share_of_calls: number; share_of_cost: number };
export type ModelMixRow = { group_id: string; group_name: string; status: PublishStatus; models: ModelShare[]; nudge: string | null };
export type ModelMixOut = { period: string; rows: ModelMixRow[] };
