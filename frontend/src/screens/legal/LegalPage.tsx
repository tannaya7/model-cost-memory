import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { IconLogo } from "../../ui/icons";

export const DRAFT_BANNER = "Draft: not yet reviewed by a lawyer. Do not rely on this as final.";

export type LegalSection = { heading: string; body: ReactNode };

/** The shared frame of the Privacy and Terms drafts: a draft banner on top, plain sections, and the open questions at the bottom. */
export function LegalPage({ title, updated, intro, sections, questions }: {
  title: string; updated: string; intro: string; sections: LegalSection[]; questions: string[];
}) {
  return (
    <div className="min-h-screen bg-bg text-ink">
      <div role="alert" className="border-b border-amber-400/40 bg-amber-400/15 px-4 py-3 text-center text-sm font-semibold">{DRAFT_BANNER}</div>
      <header className="mx-auto flex max-w-3xl items-center justify-between px-4 py-6">
        <Link to="/" className="flex items-center gap-2 font-semibold"><IconLogo size={24} /> TokenHeron</Link>
        <nav aria-label="Legal pages" className="flex gap-4 text-sm text-dim">
          <Link to="/privacy" className="hover:text-ink">Privacy</Link>
          <Link to="/terms" className="hover:text-ink">Terms</Link>
        </nav>
      </header>
      <main className="mx-auto max-w-3xl px-4 pb-16">
        <h1 className="text-3xl font-semibold tracking-tight">{title}</h1>
        <p className="mt-2 text-xs text-muted">{updated}</p>
        <p className="mt-4 text-sm text-dim">{intro}</p>
        {sections.map((s) => (
          <section key={s.heading} className="mt-8">
            <h2 className="text-lg font-semibold">{s.heading}</h2>
            <div className="mt-2 flex flex-col gap-3 text-sm leading-relaxed text-dim">{s.body}</div>
          </section>
        ))}
        <section className="mt-12 rounded-lg border border-white/15 p-4" aria-labelledby="open-questions">
          <h2 id="open-questions" className="text-lg font-semibold">Open questions for the lawyer and the owner</h2>
          <p className="mt-1 text-sm text-dim">Things we could not confirm, or that are placeholders. This list goes away once they are settled.</p>
          <ul className="mt-3 list-disc space-y-1.5 pl-5 text-sm text-dim">
            {questions.map((q) => <li key={q}>{q}</li>)}
          </ul>
        </section>
        <p className="mt-8 text-xs text-muted"><Link to="/" className="hover:text-ink">Back to the home page</Link></p>
      </main>
    </div>
  );
}

export const CONTACT = "[contact address to be added by the owner]";
