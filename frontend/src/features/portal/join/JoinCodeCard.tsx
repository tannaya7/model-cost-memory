import { Link } from "react-router-dom";
import { Panel } from "../../../ui/primitives";
import { ButtonLink } from "../../../ui/primitives";
import { JOIN } from "../copy";
import { Explain } from "../shared/Explain";
import { CopyBox, SetupLine } from "./SetupLine";
import type { JoinCode } from "./api";

const when = (iso: string) => {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? "in 24 hours" : d.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
};

/** Shown once, right after a person joins: their own code and the one line to paste. */
export function JoinCodeCard({ code, goTo }: { code: JoinCode; goTo: string }) {
  return (
    <Panel className="p-6" aria-label={JOIN.codeHeading} data-testid="join-code-card">
      <div className="flex items-center gap-2">
        <h2 className="text-xl font-semibold tracking-tight">{JOIN.codeHeading}</h2>
        <Explain id="join.code" about={JOIN.codeHeading} />
      </div>
      <p className="mt-2 text-sm text-dim">{JOIN.codeText}</p>
      <div className="mt-4"><CopyBox text={code.command} label={JOIN.lineLabel} buttonLabel={JOIN.copy} hint="join.copyLine" okText={JOIN.copied} testId="join-code-line" /></div>
      <p className="mt-2 text-[13px] text-dim">{JOIN.codeExpires(when(code.expires_at))}</p>
      <div className="mt-4"><SetupLine command={code.command} /></div>
      <div className="mt-5"><ButtonLink to={goTo} variant="primary">{JOIN.codeGoOn}</ButtonLink></div>
    </Panel>
  );
}

/** When a code could not be made: the person is still in, and told what to do next. */
export function JoinCodeFailed({ goTo }: { goTo: string }) {
  return (
    <Panel className="p-6" data-testid="join-code-failed">
      <p role="status" className="text-sm text-dim">{JOIN.codeFailed}</p>
      <Link to={goTo} className="mt-4 inline-block rounded font-semibold text-accent underline-offset-2 hover:underline">{JOIN.codeGoOn}</Link>
    </Panel>
  );
}
