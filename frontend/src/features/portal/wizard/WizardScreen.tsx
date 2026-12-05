import { useEffect, useMemo, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { ApiError } from "../../../shared/api/apiFetch";
import { createCompany } from "../../workspaces/api/workspacesApi";
import { Button, cx, Panel } from "../../../ui/primitives";
import { useToast } from "../../../ui/Toast";
import { SUBTITLES, WIZARD } from "../copy";
import { JOIN } from "../copy";
import { useConnectLine } from "../join/api";
import { SetupLine } from "../join/SetupLine";
import { BulkInvite } from "../people/BulkInvite";
import { Explain } from "../shared/Explain";
import { ScreenHeader } from "../shared/ScreenHeader";
import { usePortal } from "../shell/context";
import { createAccount, createTree, putGroupPlan, useCatalog } from "./api";
import { clearDraft, emptyDraft, loadDraft, saveDraft, type Draft } from "./draft";
import { Step1Name } from "./Step1Name";
import { Step2Layout } from "./Step2Layout";
import { isPrice, isSeats, Step3Plans } from "./Step3Plans";
import { Step6FirstCalls } from "./Step6FirstCalls";
import { optionsFrom, problem, toBulk, type GroupDraft } from "./tree";

type StepNo = Draft["step"];

/** Screen A: six steps from nothing to a company with a layout, plans, invited people and the first AI call arriving.
 *  Progress is saved as a draft in this browser. In the sample company (`?demo=1`, or inside /demo) steps 1 to 3 work on a draft held
 *  in memory, steps 4 to 6 show the real parts with sample values, and Finish says nothing was saved. */
export function WizardScreen() {
  const portal = usePortal();
  const { pathname, search } = useLocation();
  const demo = portal.demo || pathname.startsWith("/demo") || new URLSearchParams(search).get("demo") === "1";
  const navigate = useNavigate();
  const toast = useToast();
  const initial = useMemo(() => (demo ? null : loadDraft()), [demo]);
  const [draft, setDraftState] = useState<Draft>(initial ?? emptyDraft());
  const [resumed, setResumed] = useState(Boolean(initial && (initial.step > 1 || initial.name)));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const catalog = useCatalog(!demo);
  const orgId = demo ? "northwind" : draft.orgId ?? "";
  const line = useConnectLine(orgId, !demo && draft.step >= 5 && Boolean(draft.orgId));
  const command = demo || !line.data?.command ? JOIN.sampleLine : line.data.command;

  const setDraft = (patch: Partial<Draft>) => {
    setError(null);
    setDraftState((d) => {
      const next = { ...d, ...patch };
      if (!demo) saveDraft(next);
      return next;
    });
  };
  useEffect(() => { heading.current?.focus(); }, [draft.step]);

  const go = (step: StepNo) => setDraft({ step });
  const options = useMemo(() => optionsFrom(draft.groups, draft.created), [draft.groups, draft.created]);

  const next = async () => {
    setError(null);
    const S = WIZARD;
    if (draft.step === 1) {
      if (draft.name.trim() === "") return setError(S.s1.nameEmpty);
      if (demo || draft.orgId) return go(2);
      setBusy(true);
      try {
        const made = await createCompany(draft.name.trim());
        setDraft({ orgId: made.org_id, step: 2 });
      } catch (e) {
        setError(e instanceof ApiError && (e.status === 409 || /taken|already|exists/i.test(e.message)) ? S.s1.nameTaken : S.couldNotSave);
      } finally { setBusy(false); }
      return;
    }
    if (draft.step === 2) {
      const p = problem(draft.groups, S.s2);
      if (p) return setError(p);
      if (demo || draft.treeSaved || draft.groups.length === 0) return go(3);
      setBusy(true);
      try {
        const out = await createTree(draft.orgId as string, toBulk(draft.groups));
        setDraft({ treeSaved: true, created: out.created ?? {}, step: 3 });
      } catch { setError(S.couldNotSave); } finally { setBusy(false); }
      return;
    }
    if (draft.step === 3) {
      const rows = Object.entries(draft.plans).filter(([, p]) => p.plan !== "");
      if (rows.some(([, p]) => !isSeats(p.seats) || !isPrice(p.price))) return setError(S.s3.seatsError);
      if (demo || draft.plansSaved || rows.length === 0) return go(4);
      setBusy(true);
      try {
        const plans = catalog.data?.plans ?? [];
        for (const [ref, p] of rows) {
          const gid = draft.created[ref];
          const group = draft.groups.find((x) => x.ref === ref);
          if (!gid || !group) continue;
          const found = plans.find((c) => c.plan_id === p.plan);
          const api = p.plan === "api";
          const seats = api ? null : Number(p.seats || 0);
          const price = p.price.trim() === "" ? null : Number(p.price);
          const acc = await createAccount(draft.orgId as string, {
            name: `${group.name}: ${api ? "pay per use" : found?.name ?? (p.otherName || "plan")}`,
            provider: found?.provider ?? (api ? "API" : "Other"),
            kind: api ? "api_key" : "seat_group",
            plan_id: found?.plan_id ?? null,
            seats,
            fee_usd_month_override: !api && price !== null && price !== found?.fee_usd_month ? price : null,
          });
          if (!api) await putGroupPlan(draft.orgId as string, gid, acc.account_id, seats ?? 0);
        }
        setDraft({ plansSaved: true, step: 4 });
      } catch { setError(S.couldNotSave); } finally { setBusy(false); }
      return;
    }
    if (draft.step < 6) go((draft.step + 1) as StepNo);
  };

  const finish = () => {
    if (demo) {
      toast({ message: WIZARD.sampleFinish });
      navigate("/demo/company/northwind/home");
      return;
    }
    clearDraft();
    navigate(`/company/${draft.orgId}/home`);
  };
  const startOver = () => { clearDraft(); setDraftState(emptyDraft()); setResumed(false); setError(null); };

  const step = draft.step;
  const title = WIZARD.steps[step - 1];
  const locked1 = !demo && Boolean(draft.orgId);
  return (
    <main className="mx-auto flex w-full min-w-0 max-w-4xl flex-col gap-5 p-4 sm:p-6" data-screen="wizard">
      <ScreenHeader screen="wizard" title={WIZARD.title} subtitle={SUBTITLES.wizard} />
      {demo && <p role="note" className="rounded-[10px] border border-accent-2/40 bg-accent-soft p-3 text-sm" data-testid="wizard-sample-note">{WIZARD.sampleNote}</p>}
      {resumed && (
        <p role="status" className="flex flex-wrap items-center gap-2 rounded-[10px] bg-surface-2 p-3 text-sm" data-testid="wizard-resumed">
          {WIZARD.resumed}
          <Button size="sm" variant="ghost" onClick={startOver}>{WIZARD.startOver}</Button>
        </p>
      )}
      <div className="flex min-w-0 flex-col gap-4 md:flex-row md:gap-6">
        <nav aria-label={WIZARD.rail} className="min-w-0 md:w-52 md:shrink-0">
          <div className="mb-2 flex items-center gap-2 text-xs font-semibold text-dim"><span>{WIZARD.rail}</span><Explain id="wizard.steps" about={WIZARD.rail} /></div>
          <ol className="flex max-w-full gap-2 overflow-x-auto md:flex-col">
            {WIZARD.steps.map((s, i) => (
              <li key={s} aria-current={i + 1 === step ? "step" : undefined} className={cx("shrink-0 whitespace-nowrap rounded-[10px] px-3 py-1.5 text-sm", i + 1 === step ? "bg-accent-soft font-semibold text-ink" : i + 1 < step ? "text-ok" : "text-dim")}>
                {i + 1}. {s}{i + 1 < step ? " (done)" : ""}
              </li>
            ))}
          </ol>
          <p className="mt-2 hidden text-xs text-muted md:block">{demo ? WIZARD.sampleNote : WIZARD.saved}</p>
        </nav>
        <Panel className="min-w-0 flex-1 p-4 sm:p-6">
          <div className="mb-4 flex flex-wrap items-baseline justify-between gap-2">
            <h2 ref={heading} tabIndex={-1} className="text-xl font-semibold tracking-tight outline-none">{step === 1 ? WIZARD.s1.heading : step === 2 ? WIZARD.s2.heading : step === 3 ? WIZARD.s3.heading : step === 4 ? WIZARD.s4.heading : step === 5 ? WIZARD.s5.heading : WIZARD.s6.heading}</h2>
            <span className="text-sm text-dim" aria-label={title}>{WIZARD.stepOf(step)}</span>
          </div>
          {step === 1 && <Step1Name name={draft.name} interests={draft.interests} error={error} locked={locked1} onName={(name) => setDraft({ name })} onInterests={(interests) => setDraft({ interests })} />}
          {step === 2 && <Step2Layout groups={draft.groups} picked={draft.template} locked={!demo && draft.treeSaved} error={error} onChange={(groups: GroupDraft[], template) => setDraft({ groups, template })} />}
          {step === 3 && <Step3Plans groups={draft.groups} plans={draft.plans} catalog={catalog.data?.plans ?? []} catalogFailed={!demo && catalog.isError} error={error} onChange={(plans) => setDraft({ plans })} />}
          {step === 4 && (
            <BulkInvite orgId={orgId} groups={options} demo={demo} onSkip={() => go(5)} />
          )}
          {step === 5 && (
            <div className="flex flex-col gap-3">
              <p className="text-sm text-dim">{WIZARD.s5.intro}</p>
              <SetupLine command={command} />
              <p className="text-sm text-dim">{WIZARD.s5.skipNote}</p>
            </div>
          )}
          {step === 6 && <Step6FirstCalls orgId={orgId} demo={demo} command={command} />}
          {error && step > 3 && <p role="alert" className="mt-3 text-sm text-bad">{error}</p>}
          <div className="mt-6 flex flex-wrap items-center justify-between gap-2">
            <Button variant="ghost" disabled={step === 1 || busy} onClick={() => go((step - 1) as StepNo)}>{WIZARD.back}</Button>
            <div className="flex flex-wrap items-center gap-2">
              {step === 3 && <><Button variant="ghost" onClick={() => go(4)}>{WIZARD.s3.skip}</Button><Explain id="wizard.skipPlans" about={WIZARD.s3.skip} /></>}
              {step < 6 && <Button variant="primary" disabled={busy} onClick={() => void next()}>{busy ? WIZARD.working : WIZARD.next}</Button>}
              {step === 6 && <><Button variant="primary" onClick={finish}>{WIZARD.s6.finish}</Button><Explain id="wizard.finish" about={WIZARD.s6.finish} /></>}
            </div>
          </div>
        </Panel>
      </div>
    </main>
  );
}
