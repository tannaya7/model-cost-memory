/** Removing someone: three plain choices about their counted totals, what each one means, and the new keys shown once afterwards. */
import { useState } from "react";
import { ApiError } from "../../../shared/api/apiFetch";
import { Button } from "../../../ui/primitives";
import type { Departure, DepartureSpace } from "../types";

export const CHOICES: { value: DepartureSpace; label: string; effect: string }[] = [
  { value: "anonymous_totals", label: "Keep the totals, with no name", effect: "Their counted totals stay in the team's history as plain numbers. Nothing says whose they were, and no text is kept. This is the usual choice." },
  { value: "delete", label: "Delete what they counted", effect: "The personal projects they chose to count toward the team are deleted for good, with everything recorded in them. Nothing is kept." },
  { value: "handover_no_text", label: "Hand the numbers to an admin", effect: "All prompts, answers and tool calls are deleted first. Then the project and its numbers go to you. Text is never handed over." },
];

export function DepartureDialog({ who, onCancel, onDepart }: { who: string; onCancel: () => void; onDepart: (space: DepartureSpace) => Promise<Departure> }) {
  const [space, setSpace] = useState<DepartureSpace>("anonymous_totals");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<Departure | null>(null);
  const go = async () => {
    setBusy(true);
    setError(null);
    try {
      setDone(await onDepart(space));
    } catch (e) {
      setError(e instanceof ApiError || e instanceof Error ? e.message : "Something went wrong");
    } finally {
      setBusy(false);
    }
  };
  if (done) {
    return (
      <div role="group" aria-label={`${who} removed`} className="mt-3 rounded-[10px] border border-rule bg-surface-2 p-3 text-sm">
        <p className="font-semibold">{who} was removed.</p>
        {done.new_keys.length > 0 ? (
          <>
            <p className="mt-1 text-dim">The project keys they could have seen were replaced. Copy the new keys now: they are shown once.</p>
            <ul className="mt-2 flex flex-col gap-1">
              {done.new_keys.map((k) => <li key={k.project_id}>{k.name ?? k.project_id}: <code className="break-all text-xs">{k.key}</code></li>)}
            </ul>
          </>
        ) : <p className="mt-1 text-dim">No company project key needed replacing.</p>}
        <div className="mt-3 flex justify-end"><Button size="sm" variant="ghost" onClick={onCancel}>Done</Button></div>
      </div>
    );
  }
  return (
    <div role="group" aria-label={`Remove ${who}`} className="mt-3 rounded-[10px] border border-rule bg-surface-2 p-3">
      <p className="text-sm font-semibold">Remove {who}</p>
      <p className="mt-1 text-[13px] text-dim">They lose access to this company at once. Their other personal projects stay theirs. Company project keys they could have seen are replaced. What should happen to the totals they counted toward their team?</p>
      <fieldset className="mt-3 flex flex-col gap-2">
        <legend className="sr-only">What happens to the totals they counted</legend>
        {CHOICES.map((c) => (
          <label key={c.value} className="flex cursor-pointer items-start gap-2 text-sm">
            <input type="radio" name="departure" className="mt-1" checked={space === c.value} onChange={() => setSpace(c.value)} />
            <span><span className="font-semibold">{c.label}.</span> <span className="text-dim">{c.effect}</span></span>
          </label>
        ))}
      </fieldset>
      {error && <p role="alert" className="mt-2 text-[13px] text-bad">{error}</p>}
      <div className="mt-3 flex flex-wrap justify-end gap-2">
        <Button size="sm" variant="ghost" onClick={onCancel} disabled={busy}>Keep them</Button>
        <Button size="sm" variant="danger" onClick={go} disabled={busy}>{busy ? "Removing" : "Remove"}</Button>
      </div>
    </div>
  );
}
