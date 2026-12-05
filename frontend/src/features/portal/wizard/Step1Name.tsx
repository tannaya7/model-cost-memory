import { WIZARD } from "../copy";
import { Explain } from "../shared/Explain";

/** A1: the company's name, and what the person wants to find out first (changes nothing). */
export function Step1Name({ name, interests, error, locked, onName, onInterests }: {
  name: string; interests: string[]; error: string | null; locked: boolean;
  onName: (v: string) => void; onInterests: (v: string[]) => void;
}) {
  const S = WIZARD.s1;
  return (
    <div className="flex min-w-0 flex-col gap-5">
      <div>
        <div className="mb-1 flex items-center gap-2">
          <label htmlFor="wiz-name" className="text-sm font-semibold text-ink">{S.nameLabel}</label>
          <Explain id="wizard.name" about={S.nameLabel} />
        </div>
        <input id="wiz-name" value={name} disabled={locked} maxLength={80} placeholder={S.namePlaceholder} aria-invalid={Boolean(error)} aria-describedby={error ? "wiz-name-err" : undefined}
          onChange={(e) => onName(e.target.value)} className="w-full max-w-md rounded-[10px] border border-rule bg-surface px-3 py-2 text-sm text-ink" />
        {error && <p id="wiz-name-err" role="alert" className="mt-1 text-sm text-bad">{error}</p>}
      </div>
      <fieldset>
        <legend className="mb-1 flex items-center gap-2 text-sm font-semibold text-ink">{S.interestsLabel}<Explain id="wizard.interests" about={S.interestsLabel} /></legend>
        {S.interests.map((t) => (
          <label key={t} className="mt-1 flex items-center gap-2 text-sm">
            <input type="checkbox" className="h-5 w-5" checked={interests.includes(t)} onChange={(e) => onInterests(e.target.checked ? [...interests, t] : interests.filter((x) => x !== t))} /> {t}
          </label>
        ))}
      </fieldset>
      <p className="text-sm text-dim">{S.owner}</p>
      <p className="text-sm text-dim">{S.privacy}</p>
    </div>
  );
}
