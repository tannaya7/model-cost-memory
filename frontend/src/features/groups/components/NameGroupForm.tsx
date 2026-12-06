import { useEffect } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { Button } from "../../../ui/primitives";
import { CODE_NAME_NOTE, codeName } from "../../jobs/taskName";

// Same limits as the "New AI task" form.
const schema = z.object({
  name: z
    .string()
    .min(1, "Give the task a name")
    .max(100, "Keep the name under 100 characters")
    .refine((v) => codeName(v).length > 0, "Use at least one letter or number."),
  description: z.string().max(500, "Keep the description under 500 characters").optional(),
});
type Values = z.infer<typeof schema>;

export function NameGroupForm({
  id,
  busy,
  error,
  onSubmit,
  onCancel,
}: {
  id: string;
  busy: boolean;
  error: string | null;
  onSubmit: (v: { name: string; description: string | null }) => void;
  onCancel: () => void;
}) {
  const { register, handleSubmit, watch, setFocus, formState: { errors } } = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: { name: "", description: "" },
  });
  useEffect(() => setFocus("name"), [setFocus]);
  const typed = (watch("name") ?? "").trim();
  const input = "mt-1 w-full rounded-md border border-rule bg-surface px-3 py-2 text-sm text-ink placeholder:text-dim focus:border-accent focus:outline-none focus:ring-1 focus:ring-accent";
  return (
    <form
      aria-label="Name this task"
      className="mt-3 flex flex-col gap-3 rounded-[10px] border border-rule bg-surface-2 p-3"
      onSubmit={handleSubmit((v) => onSubmit({ name: v.name.trim(), description: v.description?.trim() || null }))}
    >
      <div>
        <label htmlFor={`${id}-name`} className="block text-sm font-medium text-ink">Task name, in your own words</label>
        <input id={`${id}-name`} type="text" placeholder="e.g. Read invoices" {...register("name")} className={input} />
        {errors.name && <p className="mt-1 text-xs text-bad">{errors.name.message}</p>}
        {codeName(typed) && !errors.name && (
          <p className="mt-1 text-xs text-dim">
            Code name: <code className="rounded bg-surface-3 px-1.5 py-0.5 font-mono text-ink">{codeName(typed)}</code>. {CODE_NAME_NOTE}
          </p>
        )}
      </div>
      <div>
        <label htmlFor={`${id}-desc`} className="block text-sm font-medium text-ink">
          What does this task do? <span className="text-xs font-normal text-dim">(optional)</span>
        </label>
        <textarea id={`${id}-desc`} rows={2} {...register("description")} className={input} />
        {errors.description && <p className="mt-1 text-xs text-bad">{errors.description.message}</p>}
      </div>
      <p className="text-xs text-dim" data-testid="basic-check-note">
        Every call to this task is checked automatically: the answer must not be empty. Nothing for you to set up, and the answer is never sent. You can change this on the task page.
      </p>
      {error && <p role="alert" className="text-[13px] text-bad">{error}</p>}
      <div className="flex flex-wrap justify-end gap-2">
        <Button variant="ghost" size="sm" onClick={onCancel} disabled={busy}>Cancel</Button>
        <Button variant="primary" size="sm" type="submit" disabled={busy}>{busy ? "Naming…" : "Save name"}</Button>
      </div>
    </form>
  );
}
