/** /join/:token : accept a company invite. Joining never moves or merges the person's own projects.
 *  The link is checked first (so a dead link says so before anyone presses Join). Right after joining, the person sees
 *  their own join code and the one line to paste. A join code in the address (ABCD-EFGH-JKLM) shows that line directly. */
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { ApiError } from "../shared/api/apiFetch";
import { useMe } from "../features/auth/hooks/useAuth";
import { useAcceptInvite } from "../features/workspaces/hooks/useWorkspaces";
import { JOIN } from "../features/portal/copy";
import { JoinCodeCard, JoinCodeFailed } from "../features/portal/join/JoinCodeCard";
import { JoinCodeEntry, looksLikeJoinCode } from "../features/portal/join/JoinCodeEntry";
import { makeJoinCode, useInviteCheck, type JoinCode } from "../features/portal/join/api";
import { Explain } from "../features/portal/shared/Explain";
import { Button, Panel } from "../ui/primitives";

const INVALID = "This invite link is not valid, has expired, or was already used. Ask your company admin to send you a new one.";

type Problem = { text: string; dead: boolean; wrongAddress?: boolean };

/** Plain words and a next step for each way accepting can fail. `dead` means this link can never work, so Join is hidden. */
function explain(e: unknown): Problem {
  if (e instanceof ApiError) {
    if (e.status === 404 || e.status === 410 || e.status === 400 || e.status === 422) return { text: INVALID, dead: true };
    if (e.status === 403) {
      const wrongAddress = /different email/i.test(e.message);
      return { text: wrongAddress ? e.message : "You cannot join with this account. Ask your company admin to invite the email address you sign in with.", dead: false, wrongAddress };
    }
    if (e.status === 409) return { text: "You are already part of this company. Open it from your projects page.", dead: true };
  }
  return { text: "We could not add you just now. Check your connection and try again, or ask your company admin for a new link.", dead: false };
}

/** What the company can and cannot see, in plain words (screen L1). */
function Consent() {
  return (
    <section aria-label={JOIN.canSeeTitle} className="mt-4 rounded-[12px] border border-rule bg-surface-2/60 p-4" data-testid="join-consent">
      <div className="flex items-center gap-2">
        <h2 className="text-sm font-semibold text-ink">{JOIN.canSeeTitle}</h2>
        <Explain id="join.consent" about={JOIN.canSeeTitle} />
      </div>
      <ul className="mt-2 flex flex-col gap-1 text-sm text-dim">
        {JOIN.canSee.map((t) => <li key={t}><strong className="text-ok">{JOIN.yes}:</strong> {t}</li>)}
        {JOIN.cannotSee.map((t) => <li key={t}><strong className="text-bad">{JOIN.no}:</strong> {t}</li>)}
      </ul>
      <p className="mt-3 text-sm text-dim">{JOIN.countingNote}</p>
      <p className="mt-2 text-sm text-dim">{JOIN.personalNote}</p>
    </section>
  );
}

export default function JoinCompany() {
  const { token = "" } = useParams();
  const codeMode = looksLikeJoinCode(token);
  const me = useMe();
  const accept = useAcceptInvite();
  const check = useInviteCheck(codeMode ? "" : token);
  const navigate = useNavigate();
  const [error, setError] = useState<Problem | null>(null);
  const [joined, setJoined] = useState<{ orgId: string; code: JoinCode | null } | null>(null);

  const join = async () => {
    setError(null);
    try {
      const space = await accept.mutateAsync(token);
      if (!space.org_id) {
        navigate("/projects", { replace: true });
        return;
      }
      let code: JoinCode | null = null;
      try {
        code = await makeJoinCode(space.org_id);
      } catch {
        code = null; // the person is in; the page says how to ask for a code later
      }
      setJoined({ orgId: space.org_id, code });
    } catch (e) {
      setError(explain(e));
    }
  };

  const goTo = (orgId: string) => `/company/${orgId}/me?connect=1`;

  if (joined) {
    return (
      <main className="mx-auto flex min-h-screen w-full min-w-0 max-w-xl flex-col justify-center gap-4 p-6">
        {joined.code ? <JoinCodeCard code={joined.code} goTo={goTo(joined.orgId)} /> : <JoinCodeFailed goTo={goTo(joined.orgId)} />}
      </main>
    );
  }

  if (codeMode) {
    return (
      <main className="mx-auto flex min-h-screen w-full min-w-0 max-w-xl flex-col justify-center gap-4 p-6">
        <JoinCodeEntry initial={token} />
        <Link to="/projects" className="text-sm text-dim hover:text-ink">{JOIN.yourProjects}</Link>
      </main>
    );
  }

  const c = check.data ?? null;
  const deadByCheck = c !== null && !c.ok;
  const dead = deadByCheck || Boolean(error?.dead);
  const shownError = error ?? (deadByCheck ? { text: c?.message || INVALID, dead: true } : null);
  const title = c?.ok && c.company_name ? JOIN.joinTitle(c.company_name) : JOIN.joinGeneric;

  return (
    <main className="mx-auto flex min-h-screen w-full min-w-0 max-w-md flex-col justify-center gap-4 p-6">
      <Panel className="p-6">
        <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
        {c?.ok && c.group_name && <p className="mt-2 text-sm text-ink">{JOIN.invitedAs(c.group_name)}</p>}
        <p className="mt-2 text-sm text-dim">
          {JOIN.signedInAs} <strong className="text-ink">{me.data?.email}</strong>. The invite works only for the address it was sent to.
          Your own projects stay yours and separate.
          After you join, you will see what the company's account records and who can see it.
        </p>
        {!dead && <Consent />}
        {shownError && <p role="alert" className="mt-3 text-sm text-bad">{shownError.text}</p>}
        <div className="mt-5 flex flex-wrap items-center gap-3">
          {!dead && <Button variant="primary" onClick={join} disabled={accept.isPending}>{JOIN.join}</Button>}
          {error?.wrongAddress && <Link to="/signin" className="text-sm font-semibold text-accent hover:underline">Sign in with another account</Link>}
          <Link to="/projects" className="text-sm text-dim hover:text-ink">{dead ? JOIN.yourProjects : JOIN.notNow}</Link>
        </div>
      </Panel>
      {!dead && <JoinCodeEntry />}
    </main>
  );
}
