import { Link } from "react-router-dom";
import { SHARED } from "../copy";
import { Explain } from "../shared/Explain";
import { usePortal } from "./context";

/** The line under every page of numbers: what is counted, and what is never seen. */
export function PrivacyFooter() {
  const { base } = usePortal();
  return (
    <footer className="mt-8 flex flex-wrap items-center gap-x-2 gap-y-1 border-t border-rule pt-4 text-[13px] text-dim">
      <p>{SHARED.privacyFooter}</p>
      <Explain id="home.footer" about="the privacy line" />
      <Link to={`${base}/me`} className="rounded font-semibold text-accent underline-offset-2 hover:underline focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent">{SHARED.privacyFooterLink}</Link>
    </footer>
  );
}
