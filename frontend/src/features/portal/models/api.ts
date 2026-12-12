import { apiFetch } from "../../../shared/api/apiFetch";
import type { Period } from "../api/types";
import type { ModelMixOut } from "./types";

export const fetchModelMix = (orgId: string, period: Period) => apiFetch<ModelMixOut>(`/v1/organisations/${encodeURIComponent(orgId)}/models/mix?period=${encodeURIComponent(period)}`);
