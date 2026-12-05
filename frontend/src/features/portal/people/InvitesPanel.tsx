import { useState } from "react";
import { InlineConfirm } from "../../../ui/InlineConfirm";
import { Pill } from "../../../ui/primitives";
import { useToast } from "../../../ui/Toast";
import { useDemoGuard } from "../demo/demoGuard";
import { PEOPLE } from "../copy";
import { Explain } from "../shared/Explain";
import { EmptyPanel, ErrorPanel, LoadingPanel } from "../shared/StatePanels";
import { absoluteLink, copyText, csvCell, downloadText } from "../join/clipboard";
import { fetchInviteLink } from "./api";
import { HintButton } from "./HintButton";
import { useInviteRows, usePeopleActions } from "./hooks";
import type { InviteRow } from "./types";

import { usePortal } from "../shell/context";
const I = PEOPLE.invites;
const days = (iso: string, now = Date.now()) => Math.floor((new Date(iso).getTime() - now) / 86_400_000);
const TONE = { pending: "info", used: "good", expired: "warn", withdrawn: "neutral" } as const;

/** Invites and the lost-link fix: Copy link always works (the server keeps the link), Make a new link replaces a lost or expired one,
 *  Withdraw cancels. A refusal by the browser to copy never loses the link: it is shown to copy by hand. */
export function InvitesPanel({ orgId }: { orgId: string }) {
  const { role } = usePortal();
  const listAllowed = role !== "manager"; // the server keeps the invite list for owners and admins
  const q = useInviteRows(orgId, listAllowed);
  const act = usePeopleActions(orgId);
  const guard = useDemoGuard();
  const toast = useToast();
  const [asking, setAsking] = useState<{ id: string; kind: "new" | "withdraw" } | null>(null);
  const [note, setNote] = useState<{ id: string; text: string; link?: string; error?: boolean } | null>(null);
  const [status, setStatus] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  if (!listAllowed) return <EmptyPanel title="The invite list is for admins" why="Ask an admin to send or resend invites. You can still see the people in your group on the People tab." />;
  if (q.isPending) return <LoadingPanel shape="list" />;
  if (q.isError) return <ErrorPanel error={q.error} onRetry={() => void q.refetch()} />;
  const rows: InviteRow[] = Array.isArray(q.data) ? q.data : [];
  if (rows.length === 0) return <EmptyPanel title={I.empty} why={PEOPLE.emptyWhy} />;

  const say = (text: string) => { setStatus(text); toast({ message: text }); };
  const shown = (inv: InviteRow, link: string, text: string) => setNote({ id: inv.invite_id, text, link });

  const copyLinkFor = async (inv: InviteRow, link: string | null, okText: string) => {
    if (!link) { setNote({ id: inv.invite_id, text: I.cannotShow, error: true }); return; }
    const full = absoluteLink(link);
    if (await copyText(full)) { setNote(null); say(okText); } else shown(inv, full, I.couldNotCopy);
  };
  const copy = async (inv: InviteRow) => {
    setProblem(null);
    try { const l = await fetchInviteLink(orgId, inv.invite_id); await copyLinkFor(inv, l.link, I.copiedOne(inv.email)); }
    catch { setProblem(I.failed); }
  };
  const newLink = async (inv: InviteRow) => {
    if (guard()) return;
    setBusy(true); setProblem(null);
    try { const l = await act.refreshInvite.mutateAsync(inv.invite_id); setAsking(null); await copyLinkFor(inv, l.link, I.copiedNew(inv.email)); }
    catch { setProblem(I.failed); }
    finally { setBusy(false); }
  };
  const withdraw = async (inv: InviteRow) => {
    if (guard()) return;
    setBusy(true); setProblem(null);
    try { await act.withdraw.mutateAsync(inv.invite_id); setAsking(null); say(I.withdrawn); }
    catch { setProblem(I.failed); }
    finally { setBusy(false); }
  };
  const waiting = rows.filter((r) => r.state === "pending");
  const expired = rows.filter((r) => r.state === "expired");
  const links = async () => {
    const out: { inv: InviteRow; link: string }[] = [];
    for (const inv of waiting) { try { const l = await fetchInviteLink(orgId, inv.invite_id); if (l.link) out.push({ inv, link: absoluteLink(l.link) }); } catch { /* skip */ } }
    return out;
  };
  const copyAll = async () => {
    const out = await links();
    const body = out.map((o) => `${o.inv.email}\t${o.link}`).join("\n");
    if (await copyText(body)) say(I.copiedAll(out.length)); else setNote({ id: "*", text: I.couldNotCopy, link: body });
  };
  const newAll = async () => {
    if (guard()) return;
    setBusy(true);
    try { for (const inv of expired) await act.refreshInvite.mutateAsync(inv.invite_id); say(I.madeAll(expired.length)); } catch { setProblem(I.failed); } finally { setBusy(false); }
  };
  const download = async () => {
    const out = await links();
    const csv = ["email,group,role,link", ...out.map((o) => [o.inv.email, o.inv.group_name ?? "", o.inv.role, o.link].map(csvCell).join(","))].join("\n");
    if (!downloadText("invite-links.csv", csv)) setNote({ id: "*", text: I.couldNotCopy, link: csv });
  };

  return (
    <section aria-label={PEOPLE.tabs.invites} className="min-w-0" data-testid="invites-panel">
      <div className="hidden grid-cols-[minmax(0,2fr)_minmax(0,1fr)_minmax(0,1fr)_5rem_5rem_6rem] gap-2 px-3 pb-1 text-xs font-semibold text-dim md:grid">
        <span>{I.emailCol}</span><span>{I.groupCol}</span><span>{I.roleCol}</span><span>{I.sentCol}</span><span>{I.expiresCol}</span>
        <span className="flex items-center gap-1">{I.statusCol}<Explain id="people.inviteStatus" about={I.statusCol} /></span>
      </div>
      <ul className="flex flex-col gap-2">
        {rows.map((inv) => {
          const canCopy = inv.state === "pending";
          const canNew = inv.state === "pending" || inv.state === "expired";
          return (
            <li key={inv.invite_id} data-invite={inv.email} className="min-w-0 rounded-[10px] border border-rule px-3 py-2 text-sm">
              <div className="grid min-w-0 grid-cols-1 items-center gap-2 md:grid-cols-[minmax(0,2fr)_minmax(0,1fr)_minmax(0,1fr)_5rem_5rem_6rem]">
                <span className="min-w-0 break-all font-medium">{inv.email}</span>
                <span className="text-dim">{inv.group_name ?? PEOPLE.noGroup}</span>
                <span className="text-dim">{inv.role === "member" ? PEOPLE.roleNames.member : PEOPLE.roleNames[inv.role]}</span>
                <span className="text-dim">{I.sentAgo(-days(inv.created_at))}</span>
                <span className="text-dim">{inv.state === "pending" ? I.expiresIn(days(inv.expires_at)) : "-"}</span>
                <span><Pill tone={TONE[inv.state]}>{I.states[inv.state]}</Pill></span>
              </div>
              {(canCopy || canNew) && (
                <div className="mt-2 flex flex-wrap items-center gap-2">
                  {canCopy && <HintButton hint="people.copyLink" about={I.copyLink} disabled={busy} onClick={() => void copy(inv)} aria-label={`${I.copyLink} ${inv.email}`}>{I.copyLink}</HintButton>}
                  {canNew && <HintButton hint="people.newLink" about={I.newLink} disabled={busy} onClick={() => setAsking({ id: inv.invite_id, kind: "new" })} aria-label={`${I.newLink} ${inv.email}`}>{I.newLink}</HintButton>}
                  {canCopy && <HintButton hint="people.withdraw" about={I.withdraw} variant="ghost" disabled={busy} onClick={() => setAsking({ id: inv.invite_id, kind: "withdraw" })} aria-label={`${I.withdraw} ${inv.email}`}>{I.withdraw}</HintButton>}
                </div>
              )}
              {asking?.id === inv.invite_id && asking.kind === "new" && (
                <InlineConfirm label={`${I.newLink} ${inv.email}`} confirmLabel={I.newLink} cancelLabel={PEOPLE.cancel} busy={busy} onConfirm={() => void newLink(inv)} onCancel={() => setAsking(null)}>{I.newLinkAsk}</InlineConfirm>
              )}
              {asking?.id === inv.invite_id && asking.kind === "withdraw" && (
                <InlineConfirm danger label={`${I.withdraw} ${inv.email}`} confirmLabel={I.withdraw} cancelLabel={PEOPLE.cancel} busy={busy} onConfirm={() => void withdraw(inv)} onCancel={() => setAsking(null)}>{I.withdrawAsk}</InlineConfirm>
              )}
              {note?.id === inv.invite_id && (
                <div role={note.error ? "alert" : "status"} className="mt-2 text-[13px] text-bad">
                  <p>{note.text}</p>
                  {note.link && <input readOnly value={note.link} aria-label={I.linkLabel(inv.email)} onFocus={(e) => e.currentTarget.select()} className="mt-1 w-full rounded-[10px] border border-rule bg-surface px-3 py-2 text-ink" />}
                </div>
              )}
            </li>
          );
        })}
      </ul>
      {note?.id === "*" && (
        <div role="alert" className="mt-2 text-[13px] text-bad"><p>{note.text}</p><textarea readOnly rows={4} value={note.link} aria-label={note.text} onFocus={(e) => e.currentTarget.select()} className="mt-1 w-full rounded-[10px] border border-rule bg-surface px-3 py-2 text-ink" /></div>
      )}
      {problem && <p role="alert" className="mt-2 text-sm text-bad">{problem}</p>}
      {status && <p role="status" className="mt-2 text-sm text-ok">{status}</p>}
      <div className="mt-3 flex flex-wrap items-center gap-2">
        <HintButton hint="people.copyAll" about={I.copyAll} size="md" disabled={waiting.length === 0 || busy} onClick={() => void copyAll()}>{I.copyAll}</HintButton>
        <HintButton hint="people.newLinkAll" about={I.newLinkAll} size="md" disabled={expired.length === 0 || busy} onClick={() => void newAll()}>{I.newLinkAll}</HintButton>
        <HintButton hint="people.download" about={I.download} size="md" disabled={waiting.length === 0 || busy} onClick={() => void download()}>{I.download}</HintButton>
      </div>
      <p className="mt-3 text-[13px] text-dim">{I.reminder}</p>
    </section>
  );
}
