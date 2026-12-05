/** The Provider filter of Smart compare: the main makers first, every other maker of the catalog behind
 * "More providers" (closed by default, with a search box). A maker that is selected, or that this project already
 * uses, always stays in the short list so a choice never disappears. */
import { useState } from "react";
import { cx } from "../../ui/primitives";

export const MAIN_PROVIDERS = ["anthropic", "openai", "gemini", "google", "mistral", "deepseek", "xai", "meta", "cohere", "groq"] as const;

/** Splits the catalog's provider names into the short list and the rest (both sorted). */
export function splitProviders(all: string[], selected: string[], used: string[] = []): { main: string[]; more: string[] } {
  const keep = new Set<string>([...MAIN_PROVIDERS, ...selected, ...used]);
  const names = [...new Set(all)].sort();
  return { main: names.filter((n) => keep.has(n)), more: names.filter((n) => !keep.has(n)) };
}

function Chip({ on, onClick, children }: { on: boolean; onClick: () => void; children: React.ReactNode }) {
  return (
    <button
      type="button"
      aria-pressed={on}
      onClick={onClick}
      className={cx("rounded-full border px-3 py-1 text-xs font-semibold transition-colors", on ? "border-accent bg-accent-soft text-accent-ink" : "border-rule text-dim hover:bg-surface-2")}
    >
      {children}
    </button>
  );
}

export function ProviderFilter({ names, selected, used, onChange }: { names: string[]; selected: string[]; used: string[]; onChange: (next: string[]) => void }) {
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState("");
  const { main, more } = splitProviders(names, selected, used);
  const toggle = (name: string) => onChange(selected.includes(name) ? selected.filter((x) => x !== name) : [...selected, name]);
  const shown = more.filter((n) => n.toLowerCase().includes(q.trim().toLowerCase()));
  return (
    <div className="mt-4 flex flex-col gap-2">
      <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label="Provider">
        <span className="mr-1 text-xs font-semibold text-muted">Provider</span>
        {main.map((name) => (
          <Chip key={name} on={selected.includes(name)} onClick={() => toggle(name)}>{name}</Chip>
        ))}
        {more.length > 0 && (
          <button
            type="button"
            aria-expanded={open}
            onClick={() => setOpen((v) => !v)}
            title="Shows the other companies whose models are in the price list"
            className="rounded-full border border-dashed border-rule px-3 py-1 text-xs font-semibold text-dim hover:bg-surface-2"
          >
            {open ? "Fewer providers" : `More providers (${more.length})`}
          </button>
        )}
      </div>
      {open && more.length > 0 && (
        <div className="flex flex-col gap-2 rounded-[10px] border border-rule p-3" role="group" aria-label="More providers">
          <input
            type="search"
            aria-label="Search providers"
            placeholder="Search providers"
            value={q}
            onChange={(e) => setQ(e.target.value)}
            className="w-full max-w-xs rounded-[10px] border border-rule bg-surface px-3 py-1.5 text-sm text-ink focus:outline-none focus:ring-2 focus:ring-accent/40"
          />
          <div className="flex flex-wrap gap-1.5">
            {shown.map((name) => (
              <Chip key={name} on={selected.includes(name)} onClick={() => toggle(name)}>{name}</Chip>
            ))}
            {shown.length === 0 && <span className="text-xs text-muted">No provider matches that search.</span>}
          </div>
        </div>
      )}
    </div>
  );
}
