import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { ApiError } from "../../../shared/api/apiFetch";
import { Button, Panel } from "../../../ui/primitives";
import { InlineConfirm } from "../../../ui/InlineConfirm";
import { ME } from "../copy";
import { Explain } from "../shared/Explain";
import { useDemoGuard } from "../demo/demoGuard";
import { useLeave } from "./api";

/** Leave the company, after a plain question. The sample company cannot be left. */
export function LeaveCompany({ orgId, demo }: { orgId: string; demo: boolean }) {
  const [asking, setAsking] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const leave = useLeave(orgId);
  const nav = useNavigate();
  const qc = useQueryClient();
  const guard = useDemoGuard();
  const go = () => {
    if (guard()) return;
    leave.mutate(undefined, {
      onSuccess: () => {
        void qc.invalidateQueries();
        nav("/");
      },
      onError: (e) => setError(e instanceof ApiError && e.message ? e.message : ME.leaveFailed),
    });
  };
  return (
    <Panel className="p-4" aria-label={ME.leaveTitle}>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="min-w-0">
          <h2 className="flex items-center gap-2 text-[15px] font-semibold text-ink">{ME.leaveTitle}<Explain id="me.leave" about={ME.leaveTitle} /></h2>
          <p className="mt-1 text-sm text-dim">{demo ? ME.leaveSample : ME.leaveText}</p>
        </div>
        {!asking && <Button variant="secondary" disabled={demo} onClick={() => setAsking(true)}>{ME.leaveButton}</Button>}
      </div>
      {asking && (
        <InlineConfirm label={ME.leaveTitle} confirmLabel={ME.leaveYes} cancelLabel={ME.leaveNo} danger busy={leave.isPending} error={error} onConfirm={go} onCancel={() => { setAsking(false); setError(null); }}>
          {ME.leaveSure}
        </InlineConfirm>
      )}
    </Panel>
  );
}
