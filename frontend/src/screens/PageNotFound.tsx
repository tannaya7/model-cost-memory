import { Link } from "react-router-dom";
import { useMe } from "../features/auth/hooks/useAuth";

/** Shown when a web address matches nothing, so a typo is never mistaken for the landing page. */
export default function PageNotFound() {
  const me = useMe();
  return (
    <main className="mx-auto flex min-h-screen max-w-md flex-col items-center justify-center gap-4 p-8 text-center">
      <p className="text-gradient text-7xl font-semibold tracking-tight">404</p>
      <h1 className="text-lg font-semibold">We could not find that page</h1>
      <p className="text-sm text-muted">The address may have a typo, or the page may have moved.</p>
      <div className="flex flex-wrap justify-center gap-3">
        <Link to="/" className="rounded-lg border border-white/15 px-4 py-2 text-sm font-semibold hover:bg-white/5">Go to the home page</Link>
        {me.data ? <Link to="/projects" className="rounded-lg bg-accent px-4 py-2 text-sm font-semibold text-white">Go to your dashboard</Link> : null}
      </div>
    </main>
  );
}
