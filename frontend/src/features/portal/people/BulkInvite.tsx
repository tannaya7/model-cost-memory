import { useEffect, useId, useMemo, useRef, useState } from "react";
import { Button, Pill } from "../../../ui/primitives";
import { useToast } from "../../../ui/Toast";
import { useDemoGuard } from "../demo/demoGuard";
import { PEOPLE } from "../copy";
import { Explain } from "../shared/Explain";
import { absoluteLink, copyText, csvCell, downloadText } from "../join/clipboard";
import { fetchInviteLink } from "./api";
import { usePeopleActions } from "./hooks";
import { MAX_BULK, buildRows, parseCsv, parseEmails, remark, sendable, type DraftRow } from "./parse";
import type { BulkResult, BulkResultCode, GroupOption, InviteRole } from "./types";

const B = PEOPLE.bulk;
const ROLE_LABEL: Record<InviteRole, string> = { member: PEOPLE.roleNames.member, viewer: PEOPLE.roleNames.viewer, admin: PEOPLE.roleNames.admin };
const msgs = { badAddress: B.badAddress, listedTwice: B.listedTwice, groupMissing: B.groupMissing };

type Made = { email: string; group: string; result: BulkResultCode; message: string; link: string | null; inviteId: string | null };

/** Invite many people at once: paste emails or upload a CSV, check each row (the server says what would happen to each,
 *  without making anything), then make the invites. In the sample company nothing is sent: the same screen runs on sample answers. */
export function BulkInvite({ orgId, groups, demo = false, roles = ["member", "viewer", "admin"], onMade, onSkip }: {
  orgId: string;
  groups: GroupOption[];
  demo?: boolean;
  roles?: InviteRole[];
  onMade?: (made: Made[]) => void;
  onSkip?: () => void;
}) {
  const toast = useToast();
  const act = usePeopleActions(orgId);
  const guard = useDemoGuard();
  const id = useId();
  const file = useRef<HTMLInputElement>(null);
  const counter = useRef(0);
  const nextKey = useRef(0);
  const [text, setText] = useState("");
  const [rows, setRows] = useState<DraftRow[]>([]);
  const [cut, setCut] = useState(false);
  const [fileProblem, setFileProblem] = useState<string | null>(null);
  const [checked, setChecked] = useState<Record<string, BulkResult | undefined>>({});
  const [checking, setChecking] = useState(false);
  const [checkFailed, setCheckFailed] = useState(false);
  const [making, setMaking] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [made, setMade] = useState<Made[] | null>(null);
  const [copyFail, setCopyFail] = useState<string | null>(null);
  const [bulkGroup, setBulkGroup] = useState("");

  const groupName = (gid: string | null) => groups.find((g) => g.id === gid)?.path ?? "";
  const serverProblem = (r: DraftRow) => {
    const c = checked[r.key];
    return c && c.result !== "invited" ? c.result : null;
  };
  const problemCount = rows.filter((r) => r.problem !== null || serverProblem(r) !== null).length;
  const makeable = useMemo(() => sendable(rows).filter((r) => serverProblem(r) === null), [rows, checked]); // eslint-disable-line react-hooks/exhaustive-deps

  const addRows = (raw: { email: string; groupName: string | null }[]) => {
    const start = nextKey.current;
    nextKey.current += raw.length;
    const room = Math.max(0, MAX_BULK - rows.length);
    const built = buildRows(raw.slice(0, room), groups, msgs, start);
    setCut(cut || raw.length > room);
    setRows(remark([...rows, ...built.rows], msgs));
    setChecked({});
  };

  const addFromText = () => {
    const raw = parseEmails(text);
    if (raw.length === 0) return;
    addRows(raw);
    setText("");
  };

  const onFile = async (f: File | undefined) => {
    setFileProblem(null);
    if (!f) return;
    try {
      const parsed = parseCsv(await f.text());
      if (!parsed) setFileProblem(B.uploadBad);
      else addRows(parsed);
    } catch {
      setFileProblem(B.uploadBad);
    }
    if (file.current) file.current.value = "";
  };

  const setRow = (key: string, patch: Partial<DraftRow>) => {
    setRows((rs) => rs.map((r) => (r.key === key ? { ...r, ...patch } : r)));
    if (!("selected" in patch)) setChecked({});
  };
  const takeOut = (keys: string[]) => {
    setRows((rs) => remark(rs.filter((r) => !keys.includes(r.key)), msgs));
    setChecked({});
  };

  // Ask the server what would happen to each row, without making anything. A newer answer replaces an older one.
  const signature = JSON.stringify(sendable(rows).map((r) => [r.email, r.groupId, r.role]));
  useEffect(() => {
    if (demo || made) return;
    const send = sendable(rows);
    if (send.length === 0) { setChecked({}); setChecking(false); return; }
    const ticket = ++counter.current;
    setChecking(true);
    setCheckFailed(false);
    act.bulk.mutateAsync({ rows: send.map((r) => ({ email: r.email, role: r.role, group_id: r.groupId })), dryRun: true })
      .then((out) => {
        if (ticket !== counter.current) return;
        const map: Record<string, BulkResult> = {};
        for (const res of out.results ?? []) {
          const row = send[res.row - 1];
          if (row) map[row.key] = res;
        }
        setChecked(map);
      })
      .catch(() => { if (ticket === counter.current) { setChecked({}); setCheckFailed(true); } })
      .finally(() => { if (ticket === counter.current) setChecking(false); });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [signature, demo, made]);

  const make = async () => {
    if (guard()) return;
    setError(null);
    setMaking(true);
    const send = makeable;
    try {
      let results: BulkResult[];
      if (demo) results = send.map((_r, i) => ({ row: i + 1, result: "invited" as const, message: B.results.invited }));
      else results = (await act.bulk.mutateAsync({ rows: send.map((r) => ({ email: r.email, role: r.role, group_id: r.groupId })), dryRun: false })).results ?? [];
      const out: Made[] = send.map((r, i) => {
        const res = results.find((x) => x.row === i + 1);
        return { email: r.email, group: groupName(r.groupId), result: res?.result ?? "invited", message: res ? (B.results[res.result] ?? res.message) : B.results.invited, link: res?.link ?? null, inviteId: res?.invite_id ?? null };
      });
      setMade(out);
      onMade?.(out);
    } catch {
      setError(B.failed);
    } finally {
      setMaking(false);
    }
  };

  const linkOf = async (m: Made): Promise<string | null> => {
    if (m.link) return absoluteLink(m.link);
    if (m.inviteId && !demo) {
      try {
        const l = await fetchInviteLink(orgId, m.inviteId);
        return l.link ? absoluteLink(l.link) : null;
      } catch {
        return null;
      }
    }
    return null;
  };
  const copyOne = async (m: Made) => {
    setCopyFail(null);
    const link = await linkOf(m);
    if (link && (await copyText(link))) toast({ message: PEOPLE.invites.copiedOne(m.email) });
    else if (link) setCopyFail(`${m.email}: ${link}`);
  };
  const tableText = async () => {
    const lines: string[] = [];
    for (const m of made ?? []) {
      if (m.result !== "invited") continue;
      const link = await linkOf(m);
      if (link) lines.push(`${m.email}\t${m.group}\t${link}`);
    }
    return lines;
  };
  const copyTable = async () => {
    setCopyFail(null);
    const lines = await tableText();
    const body = lines.join("\n");
    if (await copyText(body)) toast({ message: B.tableCopied });
    else setCopyFail(body);
  };
  const download = async () => {
    const lines = await tableText();
    const csv = ["email,group,link", ...lines.map((l) => l.split("\t").map(csvCell).join(","))].join("\n");
    if (!downloadText("invite-links.csv", csv)) setCopyFail(csv);
  };

  const selected = rows.filter((r) => r.selected);

  if (made) {
    const ok = made.filter((m) => m.result === "invited");
    const anyLink = made.some((m) => m.link || m.inviteId);
    return (
      <div className="flex min-w-0 flex-col gap-3" data-testid="bulk-done">
        <h3 className="text-lg font-semibold text-ink" role="status">{ok.length > 0 ? B.doneTitle(ok.length) : B.doneNone}</h3>
        {demo && <p className="text-sm text-dim">{B.sampleDone}</p>}
        <ul className="flex flex-col gap-2">
          {made.map((m) => (
            <li key={m.email} className="flex min-w-0 flex-wrap items-center gap-2 rounded-[10px] border border-rule px-3 py-2 text-sm">
              <span className="min-w-0 flex-1 break-all font-medium">{m.email}</span>
              <Pill tone={m.result === "invited" ? "good" : "warn"}>{m.message}</Pill>
              {m.result === "invited" && (m.link || m.inviteId) && !demo && <Button size="sm" onClick={() => void copyOne(m)} aria-label={`${B.copy} ${m.email}`}>{B.copy}</Button>}
              {m.result === "invited" && !m.link && !m.inviteId && !demo && <span className="text-[13px] text-dim">{B.noLink}</span>}
            </li>
          ))}
        </ul>
        {copyFail && <div role="alert" className="text-sm text-bad"><p>{PEOPLE.invites.couldNotCopy}</p><textarea readOnly rows={3} value={copyFail} onFocus={(e) => e.currentTarget.select()} aria-label={PEOPLE.invites.couldNotCopy} className="mt-1 w-full rounded-[10px] border border-rule bg-surface px-3 py-2 text-ink" /></div>}
        <div className="flex flex-wrap items-center gap-2">
          {anyLink && !demo && (
            <>
              <Button onClick={() => void copyTable()}>{B.copyAllTable}</Button>
              <Button onClick={() => void download()}>{B.downloadLinks}</Button>
            </>
          )}
          <Button variant="ghost" onClick={() => { setMade(null); setRows([]); setChecked({}); setCut(false); }}>{B.another}</Button>
        </div>
        <p className="text-[13px] text-dim">{PEOPLE.invites.reminder}</p>
      </div>
    );
  }

  return (
    <div className="flex min-w-0 flex-col gap-4" data-testid="bulk-invite">
      <div>
        <div className="mb-1 flex items-center gap-2">
          <label htmlFor={`${id}-paste`} className="text-sm font-semibold text-ink">{B.paste}</label>
          <Explain id="wizard.emails" about={B.pasteLabel} />
        </div>
        <textarea
          id={`${id}-paste`} aria-label={B.pasteLabel} rows={4} value={text} onChange={(e) => setText(e.target.value)} spellCheck={false}
          placeholder={"ana@acme.com\nben@acme.com, cleo@acme.com"}
          className="w-full rounded-[10px] border border-rule bg-surface px-3 py-2 text-sm text-ink"
        />
        <div className="mt-2 flex flex-wrap items-center gap-2">
          <Button variant="primary" onClick={addFromText} disabled={text.trim() === ""}>{PEOPLE.bulk.checkLabel}</Button>
          <span className="text-sm text-dim">or</span>
          <Button onClick={() => file.current?.click()}>{B.upload}</Button>
          <input ref={file} type="file" accept=".csv,text/csv,text/plain" hidden aria-label={B.upload} onChange={(e) => void onFile(e.target.files?.[0])} />
        </div>
        <p className="mt-1 text-xs text-muted">{B.uploadHint}</p>
        {fileProblem && <p role="alert" className="mt-1 text-sm text-bad">{fileProblem}</p>}
      </div>

      {rows.length > 0 && (
        <section aria-label={B.previewTitle(rows.length, problemCount)} className="min-w-0">
          <div className="mb-2 flex flex-wrap items-center gap-2">
            <h3 className="text-sm font-semibold text-ink" data-testid="bulk-preview-title">{B.previewTitle(rows.length, problemCount)}</h3>
            <Explain id="wizard.preview" about={B.previewTitle(rows.length, problemCount)} />
            {checking && <span className="text-xs text-dim" role="status">{B.checkingNow}</span>}
          </div>
          {cut && <p role="note" className="mb-2 text-sm text-warn">{B.limit} {B.cut}</p>}
          {checkFailed && <p role="note" className="mb-2 text-sm text-dim">{B.checkFailed}</p>}
          <div className="hidden grid-cols-[2rem_minmax(0,2fr)_minmax(0,1.4fr)_minmax(0,1fr)_minmax(0,1.4fr)_2rem] gap-2 px-3 pb-1 text-xs font-semibold text-dim md:grid">
            <span />
            <span>{B.emailCol}</span>
            <span className="flex items-center gap-1">{B.groupCol}<Explain id="people.group" about={B.groupCol} /></span>
            <span className="flex items-center gap-1">{B.roleCol}<Explain id="people.role" about={B.roleCol} /></span>
            <span>{B.resultCol}</span>
            <span />
          </div>
          <ul className="flex flex-col gap-2">
            {rows.map((r) => {
              const server = checked[r.key];
              const sp = serverProblem(r);
              const tone = r.problem || sp ? "bad" : "good";
              const words = r.problem ?? (sp ? B.results[sp] : server || demo ? B.ready : null);
              return (
                <li key={r.key} data-row={r.email} className="grid min-w-0 grid-cols-1 items-start gap-2 rounded-[10px] border border-rule px-3 py-2 text-sm md:grid-cols-[2rem_minmax(0,2fr)_minmax(0,1.4fr)_minmax(0,1fr)_minmax(0,1.4fr)_2rem] md:items-center">
                  <input type="checkbox" checked={r.selected} onChange={(e) => setRow(r.key, { selected: e.target.checked })} aria-label={B.selectRow(r.email)} className="h-5 w-5" />
                  <span className="min-w-0 break-all font-medium">{r.email}</span>
                  <select aria-label={B.groupFor(r.email)} value={r.groupId ?? ""} disabled={Boolean(r.problem)} onChange={(e) => setRow(r.key, { groupId: e.target.value || null, note: null })} className="min-w-0 rounded-[10px] border border-rule bg-surface px-2 py-1.5 text-sm">
                    <option value="">{B.pickOne}</option>
                    {groups.map((g) => <option key={g.id} value={g.id}>{g.path}</option>)}
                  </select>
                  <select aria-label={B.roleFor(r.email)} value={r.role} disabled={Boolean(r.problem)} onChange={(e) => setRow(r.key, { role: e.target.value as InviteRole })} className="min-w-0 rounded-[10px] border border-rule bg-surface px-2 py-1.5 text-sm">
                    {roles.map((ro) => <option key={ro} value={ro}>{ROLE_LABEL[ro]}</option>)}
                  </select>
                  <span className="min-w-0 text-[13px]">
                    {words && <Pill tone={tone}>{words}</Pill>}
                    {r.note && <span className="mt-1 block text-xs text-warn">{r.note}</span>}
                  </span>
                  <button type="button" aria-label={B.removeRow(r.email)} onClick={() => takeOut([r.key])} className="grid h-8 w-8 place-items-center rounded-md text-muted hover:text-ink"><span aria-hidden>×</span></button>
                </li>
              );
            })}
          </ul>
          {selected.length > 0 && (
            <div className="mt-3 flex flex-wrap items-center gap-2" role="group" aria-label={B.sameGroup}>
              <span className="text-sm text-dim">{PEOPLE.selected(selected.length)}</span>
              <select aria-label={B.sameGroup} value={bulkGroup} onChange={(e) => setBulkGroup(e.target.value)} className="min-w-0 rounded-[10px] border border-rule bg-surface px-2 py-1.5 text-sm">
                <option value="">{B.pickOne}</option>
                {groups.map((g) => <option key={g.id} value={g.id}>{g.path}</option>)}
              </select>
              <Button size="sm" disabled={!bulkGroup} onClick={() => { setRows((rs) => rs.map((r) => (r.selected ? { ...r, groupId: bulkGroup, note: null } : r))); setChecked({}); }}>{B.sameGroupApply}</Button>
              <Explain id="people.bulkGroup" about={B.sameGroup} />
              <Button size="sm" variant="ghost" onClick={() => takeOut(selected.map((r) => r.key))}>{B.removeSelected}</Button>
              <Explain id="people.bulkRemove" about={B.removeSelected} />
            </div>
          )}
          <fieldset className="mt-4">
            <legend className="text-sm font-semibold text-ink">{B.howTitle}</legend>
            <label className="mt-1 flex items-center gap-2 text-sm"><input type="radio" name={`${id}-how`} checked readOnly /> {B.mine}</label>
            <label className="mt-1 flex items-center gap-2 text-sm text-muted"><input type="radio" name={`${id}-how`} disabled /> {B.email}</label>
          </fieldset>
          {error && <p role="alert" className="mt-3 text-sm text-bad">{error}</p>}
          <div className="mt-4 flex flex-wrap items-center gap-2">
            <Button variant="primary" disabled={makeable.length === 0 || making || checking} onClick={() => void make()} className="w-full sm:w-auto">{making ? B.making : B.make(makeable.length)}</Button>
            <Explain id="wizard.makeInvites" about={B.make(makeable.length)} />
            {onSkip && <Button variant="ghost" onClick={onSkip}>{B.skip}</Button>}
          </div>
        </section>
      )}
      {rows.length === 0 && onSkip && <div><Button variant="ghost" onClick={onSkip}>{B.skip}</Button></div>}
    </div>
  );
}

export type { Made };
