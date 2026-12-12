import { useState } from "react";
import { useForm, useFieldArray } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { createJob } from "../api/jobsApi";
import { ApiError } from "../../../shared/api/apiFetch";
import type { JobCreate } from "../../../shared/api/types";
import { CHECK_KIND_LABELS } from "../checkKinds";
import { jobTitle } from "../jobTitle";
import { CODE_NAME_NOTE, codeName } from "../taskName";
import { useModalFocus } from "../../../ui/useModalFocus";

const jobFormSchema = z
  .object({
    name: z
      .string()
      .min(1, "Give the task a name")
      .max(100, "Keep the name under 100 characters")
      .refine((v) => codeName(v).length > 0, "Use at least one letter or number."),
    description: z.string().max(500, "Keep the description under 500 characters").optional(),
    // TEST_COMMAND needs a code sandbox, which v1 does not have; the backend rejects it.
    // "BASIC" is the default: it is saved as a RULES task with the one rule "the answer is not empty" (no setup).
    check_kind: z.enum(["BASIC", "ANSWER_KEY", "SCHEMA", "LATE_LABEL"]),
    fields: z.array(z.object({ name: z.string() })).optional(),
    schemaJson: z.string().optional(),
    retest_consent: z.boolean(),
  })
  .superRefine((data, ctx) => {
    if (data.check_kind === "ANSWER_KEY") {
      const validFields = (data.fields || [])
        .map((f) => f.name.trim())
        .filter(Boolean);
      if (validFields.length === 0) {
        ctx.addIssue({
          code: z.ZodIssueCode.custom,
          path: ["fields"],
          message: "Add at least one field name",
        });
      }
    } else if (data.check_kind === "SCHEMA") {
      if (!data.schemaJson || !data.schemaJson.trim()) {
        ctx.addIssue({
          code: z.ZodIssueCode.custom,
          path: ["schemaJson"],
          message: "Describe the format you expect",
        });
      } else {
        try {
          const parsed = JSON.parse(data.schemaJson);
          if (typeof parsed !== "object" || parsed === null || Array.isArray(parsed)) {
            ctx.addIssue({
              code: z.ZodIssueCode.custom,
              path: ["schemaJson"],
              message: "The format must be a JSON object, one that starts with a curly bracket",
            });
          }
        } catch {
          ctx.addIssue({
            code: z.ZodIssueCode.custom,
            path: ["schemaJson"],
            message: "That is not valid JSON. Check the brackets and quotes.",
          });
        }
      }
    }
  });

type JobFormValues = z.infer<typeof jobFormSchema>;

/** Which check fits which situation, in plain words. */
const KIND_HELP = {
  BASIC: "Recommended. Every answer is checked automatically that it is not empty. Nothing to set up; you can add stricter rules later.",
  ANSWER_KEY: "Best when each question has one right answer you know, like the total on an invoice.",
  SCHEMA: "Best when you only need the answer in the right shape, like a JSON with a category field.",
  LATE_LABEL: "Best when only a person can judge, like sorting a support ticket. You mark answers later.",
} as const;

export function JobCreatePanel({
  isOpen,
  onClose,
  onSuccess,
  onCreated,
}: {
  isOpen: boolean;
  onClose: () => void;
  onSuccess: (message: string) => void;
  /** Called with the short name the app must use, so the screen can show how to connect it. */
  onCreated?: (name: string) => void;
}) {
  const queryClient = useQueryClient();
  const [serverError, setServerError] = useState<string | null>(null);

  const {
    register,
    control,
    handleSubmit,
    watch,
    reset,
    formState: { errors },
  } = useForm<JobFormValues>({
    resolver: zodResolver(jobFormSchema),
    defaultValues: {
      name: "",
      description: "",
      check_kind: "BASIC",
      fields: [{ name: "vendor" }, { name: "invoice_number" }],
      schemaJson: JSON.stringify(
        {
          type: "object",
          required: ["category"],
          properties: {
            category: { type: "string" },
          },
        },
        null,
        2,
      ),
      retest_consent: false,
    },
  });

  const { fields, append, remove } = useFieldArray({
    control,
    name: "fields",
  });

  const selectedKind = watch("check_kind");
  const typedName = (watch("name") ?? "").trim();

  const dialogRef = useModalFocus<HTMLDivElement>(isOpen, onClose, "#job-name");

  const mutation = useMutation({
    mutationFn: (data: JobCreate) => createJob(data),
    onSuccess: (job) => {
      queryClient.invalidateQueries({ queryKey: ["jobs"] });
      onSuccess(`AI task "${jobTitle(job.name)}" created. Next, connect your app so its AI calls arrive here. The steps are just below.`);
      onCreated?.(job.name);
      reset();
      setServerError(null);
      onClose();
    },
    onError: (err: unknown) => {
      if (err instanceof ApiError && err.status === 422) {
        setServerError(err.message || "Invalid AI task settings.");
      } else if (err instanceof Error) {
        setServerError(err.message);
      } else {
        setServerError("We could not create the AI task. Please try again.");
      }
    },
  });

  function onSubmit(values: JobFormValues) {
    setServerError(null);

    let checkConfig: Record<string, unknown> = {};
    if (values.check_kind === "ANSWER_KEY") {
      const fieldNames = (values.fields || [])
        .map((f) => f.name.trim())
        .filter(Boolean);
      checkConfig = { fields: fieldNames };
    } else if (values.check_kind === "SCHEMA") {
      checkConfig = { schema: JSON.parse(values.schemaJson!) };
    }

    // "BASIC" exists only in this form: it is sent as a RULES task with the single rule "the answer is not empty".
    const kind = values.check_kind === "BASIC" ? "RULES" : values.check_kind;
    mutation.mutate({
      name: codeName(values.name),
      description: values.description?.trim() || null,
      check_kind: kind,
      check_config: values.check_kind === "BASIC" ? { rules: [{ type: "non_empty" }] } : checkConfig,
      retest_consent: values.retest_consent,
    });
  }

  if (!isOpen) return null;

  return (
    <div className="fixed inset-0 z-50 flex justify-end">
      {/* Backdrop */}
      <div
        className="fixed inset-0 bg-overlay/50 backdrop-blur-xs transition-opacity"
        onClick={onClose}
        aria-hidden="true"
      />

      {/* Slide-over Drawer */}
      <div
        ref={dialogRef}
        tabIndex={-1}
        role="dialog"
        aria-modal="true"
        aria-labelledby="job-create-title"
        className="relative z-50 flex h-full w-full max-w-3xl flex-col border-l border-rule bg-surface shadow-2xl overflow-y-auto focus:outline-none"
      >
        {/* Header */}
        <div className="sticky top-0 z-10 flex items-center justify-between border-b border-rule bg-surface px-6 py-4">
          <div>
            <h2 id="job-create-title" className="text-lg font-bold text-ink">
              Create an AI task
            </h2>
            <p className="text-xs text-dim">
              An AI task is one kind of work your app asks an AI to do, like reading invoices. Add it here, and we will show you how to connect your app to it.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close the form"
            className="rounded-md p-1.5 text-dim hover:bg-bg hover:text-ink focus:outline-none focus:ring-2 focus:ring-accent"
          >
            <svg
              className="h-5 w-5"
              fill="none"
              stroke="currentColor"
              viewBox="0 0 24 24"
              aria-hidden="true"
            >
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M6 18L18 6M6 6l12 12" />
            </svg>
          </button>
        </div>

        {/* Form Body */}
        <form onSubmit={handleSubmit(onSubmit)} className="p-6 space-y-6">
          {serverError && (
            <div
              role="alert"
              className="rounded-md border border-bad bg-bad-soft p-4 text-sm text-bad"
            >
              <p className="font-semibold">We could not create the AI task</p>
              <p className="mt-1">{serverError}</p>
            </div>
          )}

          {/* Job Name */}
          <div>
            <label htmlFor="job-name" className="block text-sm font-medium text-ink">
              Task name, in your own words <span className="text-bad">*</span>
            </label>
            <input
              id="job-name"
              type="text"
              placeholder="e.g. Read invoices"
              {...register("name")}
              className="mt-1 w-full rounded-md border border-rule bg-surface px-3 py-2 text-sm text-ink placeholder:text-dim focus:border-accent focus:outline-none focus:ring-1 focus:ring-accent"
            />
            {errors.name && (
              <p className="mt-1 text-xs text-bad">{errors.name.message}</p>
            )}
            <p className="mt-1 text-xs text-dim">
              Type it like you would say it, for example &ldquo;Read invoices&rdquo; or &ldquo;Answer support emails&rdquo;.
            </p>
            {codeName(typedName) && !errors.name && (
              <p className="mt-1 text-xs text-dim">
                Your app will use the short name <code className="rounded bg-surface-3 px-1.5 py-0.5 font-mono text-ink">{codeName(typedName)}</code>. {CODE_NAME_NOTE}
              </p>
            )}
          </div>

          {/* Description */}
          <div>
            <label htmlFor="job-desc" className="block text-sm font-medium text-ink">
              What does this task do? <span className="text-dim text-xs font-normal">(recommended, so your team knows)</span>
            </label>
            <textarea
              id="job-desc"
              rows={2}
              placeholder="Pull the total amount out of an invoice"
              {...register("description")}
              className="mt-1 w-full rounded-md border border-rule bg-surface px-3 py-2 text-sm text-ink placeholder:text-dim focus:border-accent focus:outline-none focus:ring-1 focus:ring-accent"
            />
            {errors.description && (
              <p className="mt-1 text-xs text-bad">{errors.description.message}</p>
            )}
          </div>

          {/* Check Kind */}
          <div>
            <label className="block text-sm font-medium text-ink mb-2">
              How should we check answers? <span className="text-bad">*</span>
            </label>
            <div className="flex flex-col gap-2.5">
              {(["BASIC", "ANSWER_KEY", "SCHEMA", "LATE_LABEL"] as const).map((kind) => (
                <label key={kind} className="flex items-start gap-2 text-sm cursor-pointer">
                  <input
                    type="radio"
                    value={kind}
                    {...register("check_kind")}
                    className="text-accent focus:ring-accent"
                  />
                  <span><span className="font-medium">{kind === "BASIC" ? "Basic check (recommended)" : CHECK_KIND_LABELS[kind]}</span><span className="block text-xs text-dim">{KIND_HELP[kind]}</span></span>
                </label>
              ))}
            </div>
          </div>

          {/* Check Settings & Example (2-column layout) */}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {/* Left: Input configuration */}
            <div className="rounded-card border border-rule bg-surface p-4">
              {selectedKind === "ANSWER_KEY" ? (
                <div>
                  <div className="flex items-center justify-between mb-2">
                    <label className="block text-sm font-medium text-ink">
                      Fields to compare with the right answer <span className="text-bad">*</span>
                    </label>
                    <button
                      type="button"
                      onClick={() => append({ name: "" })}
                      className="text-xs font-semibold text-accent hover:underline"
                    >
                      + Add a field
                    </button>
                  </div>
                  <div className="space-y-2 max-h-56 overflow-y-auto pr-1">
                    {fields.map((field, index) => (
                      <div key={field.id} className="flex items-center gap-2">
                        <input
                          type="text"
                          placeholder="e.g. total"
                          aria-label={`Field ${index + 1} to compare with the right answer`}
                          {...register(`fields.${index}.name` as const)}
                          className="flex-1 rounded-md border border-rule bg-surface px-2.5 py-1.5 text-xs text-ink placeholder:text-dim focus:border-accent focus:outline-none focus:ring-1 focus:ring-accent"
                        />
                        {fields.length > 1 && (
                          <button
                            type="button"
                            onClick={() => remove(index)}
                            aria-label={`Remove field ${index + 1}`}
                            className="rounded p-1 text-dim hover:bg-bg hover:text-bad"
                          >
                            <svg className="h-4 w-4" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden="true">
                              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M19 7l-.867 12.142A2 2 0 0116.138 21H7.862a2 2 0 01-1.995-1.858L5 7m5 4v6m4-6v6m1-10V4a1 1 0 00-1-1h-4a1 1 0 00-1 1v3M4 7h16" />
                            </svg>
                          </button>
                        )}
                      </div>
                    ))}
                  </div>
                  {errors.fields && (
                    <p className="mt-2 text-xs text-bad">{errors.fields.message}</p>
                  )}
                </div>
              ) : selectedKind === "BASIC" ? (
                <div className="text-sm" data-testid="basic-nothing-to-set">
                  <p className="font-medium text-ink">Nothing to set up</p>
                  <p className="mt-1 text-xs text-dim">
                    Each answer is checked on your own computer that it is not empty, so the counter moves from the first call. You can add stricter rules (length, valid JSON) from the task's page whenever you like.
                  </p>
                </div>
              ) : selectedKind === "LATE_LABEL" ? (
                <div className="text-sm">
                  <p className="font-medium text-ink">Nothing to set up</p>
                  <p className="mt-1 text-xs text-dim">
                    Answers start as not checked yet. You or another system mark each one right or wrong later, from the AI call's detail panel or with <code className="font-mono">POST /v1/runs/&#123;id&#125;/label</code>.
                  </p>
                </div>
              ) : (
                <div>
                  <label htmlFor="schema-json" className="block text-sm font-medium text-ink mb-1">
                    The format to check (JSON schema) <span className="text-bad">*</span>
                  </label>
                  <textarea
                    id="schema-json"
                    rows={8}
                    {...register("schemaJson")}
                    className="w-full font-mono text-xs rounded-md border border-rule bg-bg p-2.5 text-ink focus:border-accent focus:outline-none focus:ring-1 focus:ring-accent"
                  />
                  {errors.schemaJson && (
                    <p className="mt-1 text-xs text-bad">{errors.schemaJson.message}</p>
                  )}
                </div>
              )}
            </div>

            {/* Right: Worked Example */}
            <div className="rounded-card border border-rule bg-bg p-4 flex flex-col justify-between">
              <div>
                <h4 className="text-xs font-semibold uppercase tracking-wider text-dim mb-2">
                  Example ({selectedKind === "BASIC" ? "Basic check" : CHECK_KIND_LABELS[selectedKind]})
                </h4>
                {selectedKind === "BASIC" ? (
                  <div className="space-y-3 text-xs">
                    <p className="text-dim">The quickest way to start: an answer passes when it is not empty.</p>
                    <div className="rounded-md border border-rule bg-surface p-2.5 text-dim">
                      The AI returns text: <span className="font-semibold text-ok">passed</span>. The AI returns nothing: <span className="font-semibold text-bad">failed</span>.
                    </div>
                  </div>
                ) : selectedKind === "LATE_LABEL" ? (
                  <div className="space-y-3 text-xs">
                    <p className="text-dim">
                      For work only a person can judge, such as sorting a support ticket.
                    </p>
                    <div className="rounded-md border border-rule bg-surface p-2.5 text-dim">
                      The AI answers "billing". A support agent later sees the ticket was about a refund and marks the answer <span className="font-semibold text-bad">wrong</span>.
                    </div>
                  </div>
                ) : selectedKind === "ANSWER_KEY" ? (
                  <div className="space-y-3 text-xs">
                    <p className="text-dim">
                      An answer is correct when each listed field matches the right answer.
                    </p>
                    <div className="rounded-md border border-rule bg-surface p-2.5">
                      <div className="font-semibold text-ink mb-1">Example fields:</div>
                      <ul className="list-disc list-inside space-y-0.5 font-mono text-dim">
                        <li>vendor</li>
                        <li>invoice_number</li>
                        <li>date</li>
                        <li>total</li>
                      </ul>
                    </div>
                  </div>
                ) : (
                  <div className="space-y-3 text-xs">
                    <p className="text-dim">
                      An answer is correct when it has the format you describe.
                    </p>
                    <div className="rounded-md border border-rule bg-surface p-2.5 font-mono overflow-x-auto text-dim">
                      <pre>
{`{
  "type": "object",
  "required": ["category"],
  "properties": {
    "category": { "type": "string" }
  }
}`}
                      </pre>
                    </div>
                  </div>
                )}
              </div>
            </div>
          </div>

          {/* Re-test Consent */}
          <div className="rounded-card border border-rule bg-surface p-4">
            <label className="flex items-start gap-3 cursor-pointer">
              <input
                type="checkbox"
                {...register("retest_consent")}
                className="mt-1 h-4 w-4 rounded border-rule text-accent focus:ring-accent"
              />
              <div>
                <span className="text-sm font-medium text-ink">Let us try your tasks on other models</span>
                <p className="mt-0.5 text-xs text-dim">
                  Allow this task's questions to be sent to other AI providers to see whether a cheaper model does as well.
                </p>
              </div>
            </label>
          </div>

          {/* Actions */}
          <div className="flex items-center justify-end gap-3 pt-4 border-t border-rule">
            <button
              type="button"
              onClick={onClose}
              className="rounded-md border border-rule bg-surface px-4 py-2 text-sm font-medium text-dim hover:bg-bg hover:text-ink"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={mutation.isPending}
              className="rounded-md bg-accent px-5 py-2 text-sm font-semibold text-on-accent shadow-sm hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-50"
            >
              {mutation.isPending ? "Creating..." : "Create AI task"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
