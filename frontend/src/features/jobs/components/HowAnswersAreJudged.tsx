/** "How answers are judged": the rules a task is checked by. The package runs them on the answer inside the app and sends only
 * pass or fail with short reason codes, never the answer. Shown for tasks judged by rules and for tasks with no check yet. */
import { useState } from "react";
import type { Job } from "../../../shared/api/types";
import { Button, Panel } from "../../../ui/primitives";
import { useToast } from "../../../ui/Toast";
import { EMPTY_STATE, fromRules, reasonText, toRules, type EditorState } from "../rules/presets";
import type { Rule } from "../rules/types";
import { usePreviewRules, useSaveRules } from "../rules/useRules";
import { EvidenceBadge } from "./EvidenceBadge";

export const NO_CHECK_MESSAGE = "Without a check, we can show cost and speed but not quality.";
export const SHAPE_NOT_RIGHT = "This checks the shape of answers, not whether they are right.";

const FIELD = "rounded-[10px] border border-rule bg-surface px-3 py-2 text-sm text-ink outline-none placeholder:text-muted focus:border-accent";

function savedRules(job: Job): Rule[] {
  const cfg = job.check_config as { rules?: Rule[] } | null;
  return (job.check_kind as string) === "RULES" && Array.isArray(cfg?.rules) ? cfg.rules : [];
}

export function HowAnswersAreJudged({ job }: { job: Job }) {
  const kind = job.check_kind as string;
  if (kind !== "RULES" && kind !== "LATE_LABEL") return null;
  return <Editor job={job} />;
}

function Editor({ job }: { job: Job }) {
  const isRules = (job.check_kind as string) === "RULES";
  const initial = fromRules(savedRules(job));
  const [open, setOpen] = useState(false);
  const [state, setState] = useState<EditorState>(isRules ? initial.state : EMPTY_STATE);
  const [sample, setSample] = useState("");
  const [error, setError] = useState<string | null>(null);
  const save = useSaveRules(job.name);
  const preview = usePreviewRules(job.name);
  const toast = useToast();
  const set = <K extends keyof EditorState>(key: K, value: EditorState[K]) => setState((s) => ({ ...s, [key]: value }));
  const count = savedRules(job).length;

  const build = (): Rule[] | null => {
    const built = toRules(state);
    if ("error" in built) {
      setError(built.error);
      return null;
    }
    setError(null);
    return [...built.rules, ...initial.rest];
  };
  const onSave = (e: React.FormEvent) => {
    e.preventDefault();
    const rules = build();
    if (rules) save.mutate(rules, { onSuccess: () => { setOpen(false); toast({ message: "Rules saved" }); } });
  };
  const onTry = () => {
    const rules = build();
    if (rules) preview.mutate({ sample, rules });
  };

  return (
    <Panel className="flex flex-col gap-3 p-4 md:p-5" data-testid="how-judged">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="text-sm font-semibold text-ink">How answers are judged</h2>
        {isRules && <EvidenceBadge kind="RULES" />}
      </div>
      {isRules ? (
        <p className="text-sm text-dim">
          {count} rule{count === 1 ? "" : "s"} set. Your app checks each answer itself and sends only pass or fail, never the answer.
        </p>
      ) : (
        <>
          <p className="text-sm text-dim">{NO_CHECK_MESSAGE}</p>
          <p className="text-xs text-muted" data-testid="basic-check-explain">The basic check marks an answer as passed when it is not empty, so the count toward the 25 starts moving. It applies to new calls from now on.</p>
        </>
      )}
      <p className="text-xs text-muted">{SHAPE_NOT_RIGHT}</p>
      {!open ? (
        <div className="flex gap-2">
          {!isRules && (
            <Button
              variant="primary"
              disabled={save.isPending}
              onClick={() => save.mutate([{ type: "non_empty" } as Rule], { onSuccess: () => toast({ message: "Basic check on: every new call is checked automatically" }) })}
            >
              Use the basic check
            </Button>
          )}
          <Button onClick={() => setOpen(true)}>{isRules ? "Edit the rules" : "Set up a check"}</Button>
          {isRules && (
            <Button onClick={() => save.mutate(null, { onSuccess: () => toast({ message: "Rule checking turned off" }) })} disabled={save.isPending}>
              Turn off
            </Button>
          )}
        </div>
      ) : (
        <form onSubmit={onSave} className="flex max-w-2xl flex-col gap-3">
          <label className="flex items-center gap-2 text-sm text-ink">
            <input type="checkbox" checked={state.notEmpty} onChange={(e) => set("notEmpty", e.target.checked)} /> Must not be empty
          </label>
          <div className="flex flex-col gap-2">
            <label className="flex items-center gap-2 text-sm text-ink">
              <input type="checkbox" checked={state.validJson} onChange={(e) => set("validJson", e.target.checked)} /> Must be valid JSON with these fields
            </label>
            {state.validJson && (
              <input aria-label="Field names" className={FIELD} placeholder="total, currency (separate with commas)" value={state.keys} onChange={(e) => set("keys", e.target.value)} />
            )}
          </div>
          <label className="flex flex-col gap-1 text-sm text-ink">
            Max length (characters)
            <input inputMode="numeric" className={FIELD} placeholder="2000" value={state.maxLength} onChange={(e) => set("maxLength", e.target.value)} />
          </label>
          <label className="flex flex-col gap-1 text-sm text-ink">
            Must not contain (one text per line)
            <textarea rows={2} className={FIELD} placeholder="as an AI" value={state.forbidden} onChange={(e) => set("forbidden", e.target.value)} />
          </label>
          <div className="flex flex-col gap-1 text-sm text-ink">
            <label htmlFor="rule-pattern">Must match pattern</label>
            <div className="flex gap-2">
              <select aria-label="Pattern rule" className={FIELD} value={state.patternMust} onChange={(e) => set("patternMust", e.target.value as "match" | "not_match")}>
                <option value="match">Must match</option>
                <option value="not_match">Must not match</option>
              </select>
              <input id="rule-pattern" className={`${FIELD} min-w-0 flex-1 font-mono`} placeholder="^[A-Z]{3}-[0-9]+$" value={state.pattern} onChange={(e) => set("pattern", e.target.value)} />
            </div>
            <p className="text-xs text-muted">A short pattern (up to 200 characters). Lookbehind and back-references are not supported.</p>
          </div>
          <label className="flex items-center gap-2 text-sm text-ink">
            <input type="checkbox" checked={state.notCutOff} onChange={(e) => set("notCutOff", e.target.checked)} /> Must not be cut off at the length limit
          </label>
          <details className="text-sm">
            <summary className="cursor-pointer font-semibold text-dim">Advanced: JSON Schema</summary>
            <textarea
              aria-label="JSON Schema"
              rows={5}
              className={`${FIELD} mt-2 w-full font-mono text-xs`}
              placeholder='{"type": "object", "required": ["total"]}'
              value={state.schema}
              onChange={(e) => set("schema", e.target.value)}
            />
            <p className="mt-1 text-xs text-muted">Supported: type, required, properties, enum, minLength, maxLength, items.</p>
          </details>
          <section className="flex flex-col gap-2 rounded-[10px] border border-rule bg-surface-2/50 p-3">
            <label htmlFor="rule-sample" className="text-sm font-semibold text-ink">Try it on a sample answer</label>
            <textarea id="rule-sample" rows={3} className={FIELD} placeholder="Paste an example answer. It is judged and not stored." value={sample} onChange={(e) => setSample(e.target.value)} />
            <div className="flex items-center gap-3">
              <Button type="button" onClick={onTry} disabled={preview.isPending || !sample.trim()}>Try it</Button>
              {preview.data && (
                <p role="status" className={`text-sm font-semibold ${preview.data.passed ? "text-ok" : "text-bad"}`}>
                  {preview.data.passed ? "Passes these rules" : "Fails these rules"}
                </p>
              )}
            </div>
            {preview.data && !preview.data.passed && (
              <ul className="list-disc pl-5 text-xs text-dim">{preview.data.reasons.map((r) => <li key={r}>{reasonText(r)}</li>)}</ul>
            )}
            {preview.isError && <p role="alert" className="text-xs text-bad">We could not try the sample. Check the rules and try again.</p>}
          </section>
          {error && <p role="alert" className="text-xs text-bad">{error}</p>}
          {save.isError && <p role="alert" className="text-xs text-bad">We could not save these rules. Check them and try again.</p>}
          <div className="flex gap-2">
            <Button type="submit" variant="primary" disabled={save.isPending}>{save.isPending ? "Saving..." : "Save rules"}</Button>
            <Button type="button" onClick={() => { setOpen(false); setError(null); }}>Cancel</Button>
          </div>
        </form>
      )}
    </Panel>
  );
}
