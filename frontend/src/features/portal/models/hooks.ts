import { useQuery } from "@tanstack/react-query";
import type { Period } from "../api/types";
import { fetchModelMix } from "./api";

export const useModelMix = (orgId: string, period: Period, enabled = true) =>
  useQuery({ queryKey: ["portal", orgId, "models", period], queryFn: () => fetchModelMix(orgId, period), enabled: enabled && Boolean(orgId), retry: false });
