import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { Period } from "../api/types";
import {
  applyScenario, createAccount, createScenario, deleteScenario, fetchAccounts, fetchAdvisor, fetchCatalog, fetchScenarios, patchAccount, postWhatIf, putGroupPlan, putReading,
} from "./api";
import type { AccountIn, AccountPatch, ScenarioIn, WhatIfChoice } from "./types";

const key = (orgId: string, ...rest: Array<string | number>) => ["portal", orgId, "advisor", ...rest] as const;

export const useAdvisor = (orgId: string, period: Period, enabled = true) =>
  useQuery({ queryKey: key(orgId, "advice", period), queryFn: () => fetchAdvisor(orgId, period), enabled: enabled && Boolean(orgId), retry: false });

export const useCatalog = (enabled = true) => useQuery({ queryKey: ["portal", "plans", "catalog"], queryFn: fetchCatalog, enabled, retry: false });
export const useAccounts = (orgId: string, enabled = true) => useQuery({ queryKey: key(orgId, "accounts"), queryFn: () => fetchAccounts(orgId), enabled: enabled && Boolean(orgId), retry: false });
export const useScenarios = (orgId: string, enabled = true) => useQuery({ queryKey: key(orgId, "scenarios"), queryFn: () => fetchScenarios(orgId), enabled: enabled && Boolean(orgId), retry: false });

/** The live what-if. Pure arithmetic on the server, so it is safe to run on every change. */
export const useWhatIf = (orgId: string, choices: WhatIfChoice[]) =>
  useQuery({
    queryKey: key(orgId, "whatif", JSON.stringify(choices)),
    queryFn: () => postWhatIf(orgId, { choices }),
    enabled: Boolean(orgId) && choices.length > 0,
    placeholderData: keepPreviousData,
    retry: false,
    staleTime: 30_000,
  });

export function useAdvisorWrites(orgId: string) {
  const qc = useQueryClient();
  const refresh = () => qc.invalidateQueries({ queryKey: ["portal", orgId, "advisor"] });
  return {
    saveScenario: useMutation({ mutationFn: (b: ScenarioIn) => createScenario(orgId, b), onSuccess: refresh }),
    removeScenario: useMutation({ mutationFn: (id: string) => deleteScenario(orgId, id), onSuccess: refresh }),
    apply: useMutation({ mutationFn: (id: string) => applyScenario(orgId, id), onSuccess: refresh }),
    patchAccount: useMutation({ mutationFn: (v: { id: string; body: AccountPatch }) => patchAccount(orgId, v.id, v.body), onSuccess: refresh }),
    addAccount: useMutation({
      mutationFn: async (v: { body: AccountIn; groupId: string | null }) => {
        const made = await createAccount(orgId, v.body);
        if (v.groupId && v.body.seats) await putGroupPlan(orgId, v.groupId, { account_id: made.account_id, seats: v.body.seats });
        return made;
      },
      onSuccess: refresh,
    }),
    saveReading: useMutation({ mutationFn: (v: { groupId: string; percent: number }) => putReading(orgId, v.groupId, v.percent), onSuccess: refresh }),
  };
}
