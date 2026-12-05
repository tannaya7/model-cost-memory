import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { ApiError } from "../../../shared/api/apiFetch";
import { ThemeToggle } from "../../../ui/ThemeToggle";
import { DEMO, SHARED, SUBTITLES } from "../copy";
import { Explain } from "../shared/Explain";
import { ErrorPanel, LoadingPanel } from "../shared/StatePanels";
import { fetchPersonas, startDemoSession } from "./demoApi";
import { firstPage, MOCK_DEMO_ORG, type DemoPersona } from "./persona";
import { forgetTourDone } from "./tour";

const focus = "focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent";

/** The first page of the sample: a plain headline, three big choices, a note that the data is made up, and a tour button. */
export function DemoLandingScreen() {
  const navigate = useNavigate();
  const [busy, setBusy] = useState<DemoPersona | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  const personas = useQuery({ queryKey: ["demo", "personas"], queryFn: fetchPersonas, retry: false });

  const begin = async (persona: DemoPersona, withTour: boolean) => {
    if (busy) return;
    setBusy(persona);
    setFailed(null);
    try {
      const out = await startDemoSession(persona);
      if (withTour) forgetTourDone();
      navigate(`/demo/company/${out.company_id || MOCK_DEMO_ORG}/${firstPage(persona)}?as=${persona}`);
    } catch (e) {
      setFailed(e instanceof ApiError && e.status === 503 ? DEMO.startFailedOff : DEMO.startFailed);
      setBusy(null);
    }
  };

  return (
    <main className="relative min-h-screen w-full overflow-x-hidden bg-bg text-ink" data-testid="demo-landing">
      <div aria-hidden className="pointer-events-none absolute inset-0 bg-gradient-to-br from-accent-soft via-transparent to-accent-2/10" />
      <div className="relative mx-auto flex max-w-5xl flex-col gap-8 px-4 py-8 sm:px-6 md:py-14">
        <div className="flex items-center justify-between gap-3">
          <span className="rounded bg-accent-2 px-2 py-0.5 text-[11px] font-bold tracking-[0.14em] text-white">{SHARED.sampleBanner}</span>
          <ThemeToggle />
        </div>
        <header>
          <h1 className="max-w-3xl break-words text-3xl font-semibold tracking-tight sm:text-4xl">{DEMO.headline}</h1>
          <p className="mt-3 max-w-2xl text-base text-dim">{DEMO.intro}</p>
          <p className="mt-2 text-sm text-dim" data-subtitle="demoLanding">{SUBTITLES.demoLanding}</p>
        </header>

        <section aria-labelledby="demo-choose" className="flex flex-col gap-3">
          <h2 id="demo-choose" className="flex items-center gap-2 text-lg font-semibold">
            {DEMO.chooseTitle}
            <Explain id="demo.choice" about={DEMO.chooseTitle} />
          </h2>
          {personas.isPending && <LoadingPanel shape="list" />}
          {personas.isError && <ErrorPanel error={personas.error} onRetry={() => void personas.refetch()} />}
          {personas.data && (
            <ul className="grid gap-4 md:grid-cols-3">
              {personas.data.personas.map((p) => (
                <li key={p.persona} className="min-w-0">
                  <button
                    type="button"
                    disabled={busy !== null}
                    onClick={() => void begin(p.persona, false)}
                    data-persona={p.persona}
                    className={`flex h-full min-h-32 w-full flex-col items-start gap-2 rounded-[16px] border border-rule bg-surface p-5 text-left transition hover:border-accent hover:shadow-lg disabled:opacity-60 ${focus}`}
                  >
                    <span className="text-lg font-semibold">{p.title}</span>
                    <span className="text-sm text-dim">{p.what_you_see}</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
          {failed && <p role="alert" className="text-sm font-semibold text-bad">{failed}</p>}
        </section>

        <section className="flex flex-col gap-3 rounded-[16px] border border-accent-2/40 bg-surface p-5" aria-label={SHARED.sampleBanner}>
          <p className="text-sm text-ink"><strong className="tracking-wide">{SHARED.sampleBanner}.</strong> {DEMO.sampleNote} {DEMO.noSignup}</p>
          <p className="flex items-center gap-2 text-sm text-dim">{DEMO.duration} <Explain id="demo.time" about={DEMO.duration} /></p>
          <div className="flex flex-wrap items-center gap-3">
            <button
              type="button"
              disabled={busy !== null}
              onClick={() => void begin("admin", true)}
              data-testid="start-tour"
              className={`min-h-11 rounded-[12px] bg-accent px-5 text-sm font-semibold text-white transition disabled:opacity-60 ${focus}`}
            >
              {DEMO.startTour}
            </button>
            <Explain id="demo.start" about={DEMO.startTour} />
            <span className="text-sm text-dim">{DEMO.startTourNote}</span>
          </div>
        </section>

        <p>
          <Link to="/signin" className={`inline-flex min-h-11 items-center rounded font-semibold text-accent underline-offset-2 hover:underline ${focus}`}>{DEMO.mine}</Link>
          <span className="ml-2 align-middle"><Explain id="demo.mine" about={DEMO.mine} /></span>
        </p>
      </div>
    </main>
  );
}
