import { useState } from "react";
import { z } from "zod";
import { Button } from "../../../ui/primitives";
import { useToast } from "../../../ui/Toast";
import { usePatchProject } from "../hooks/useProjects";

const feeSchema = z.number({ error: "Enter an amount in dollars." }).min(0, "The amount cannot be negative.").max(100000, "The most you can enter is $100,000.");
const field = "w-40 rounded-[10px] border border-rule bg-surface-2 px-3 py-2 text-sm text-ink outline-none transition-colors placeholder:text-muted focus:border-accent";

/** What the owner pays for their plan each month. Saved on the project (plan_fee_usd_month); null clears it. */
export function PlanFeeField({ projectId, saved }: { projectId: string; saved: number | null }) {
  const patch = usePatchProject();
  const toast = useToast();
  const [draft, setDraft] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const value = draft ?? (saved === null ? "" : String(saved));

  const send = async (fee: number | null) => {
    setError(null);
    try {
      await patch.mutateAsync({ id: projectId, input: { plan_fee_usd_month: fee } });
      setDraft(null);
      toast({ message: fee === null ? "Plan fee cleared" : `Plan fee saved: $${fee.toFixed(2)} a month` });
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not save");
    }
  };
  const save = () => {
    const text = value.trim();
    const parsed = feeSchema.safeParse(text === "" ? NaN : Number(text));
    if (!parsed.success) return setError(parsed.error.issues[0]?.message ?? "Enter an amount in dollars.");
    return void send(Math.round(parsed.data * 100) / 100);
  };

  return (
    <div className="mt-5 border-t border-rule pt-4" data-testid="plan-fee-field">
      <label htmlFor="plan-fee" className="block text-xs font-semibold text-dim">What you pay for your plan each month (USD)</label>
      <div className="mt-1.5 flex flex-wrap items-center gap-2">
        <span className="text-sm text-dim">$</span>
        <input id="plan-fee" type="number" inputMode="decimal" step="0.01" className={field} value={value} onChange={(e) => { setDraft(e.target.value); setError(null); }} aria-invalid={error ? true : undefined} aria-describedby="plan-fee-help" disabled={patch.isPending} />
        <Button variant="primary" size="sm" onClick={save} disabled={patch.isPending}>Save</Button>
        <Button variant="ghost" size="sm" onClick={() => void send(null)} disabled={patch.isPending || (saved === null && draft === null)}>Clear</Button>
      </div>
      <p id="plan-fee-help" className="mt-1.5 text-xs text-muted">Used only to show what each AI task cost you. You can change or clear it any time.</p>
      {error && <p role="alert" className="mt-1.5 text-xs text-bad">{error}</p>}
    </div>
  );
}
