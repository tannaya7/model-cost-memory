import { useMemo, useState } from "react";
import { DepartureDialog } from "../../teams/components/DepartureDialog";
import { TypedConfirm } from "../../../ui/TypedConfirm";
import { Button, Pill } from "../../../ui/primitives";
import { useToast } from "../../../ui/Toast";
import type { CompanyRole } from "../../../shared/api/types";
import { useDemoGuard } from "../demo/demoGuard";
import { PEOPLE } from "../copy";
import { Explain } from "../shared/Explain";
import { EmptyPanel, ErrorPanel, LoadingPanel } from "../shared/StatePanels";
import { HintButton } from "./HintButton";
import { useGroups, useManagers, usePeople, usePeopleActions } from "./hooks";
import type { Member } from "./types";

type RoleChoice = "admin" | "manager" | "member" | "viewer";
const ROLE_ORDER: RoleChoice[] = ["member", "manager", "admin", "viewer"];
const COLS = "md:grid-cols-[2rem_minmax(0,2fr)_minmax(0,1.5fr)_minmax(0,1fr)_6rem_5rem]";

const who = (m: Member) => m.name || m.email || PEOPLE.noName;

/** G1: who is here and where they sit. Never how much anyone used AI. Owners and admins change things; a manager only reads. */
export function PeopleTable({ orgId, canEdit, canMakeAdmin, onInvite, showEmails = true }: { orgId: string; canEdit: boolean; canMakeAdmin: boolean; onInvite: () => void; showEmails?: boolean }) {
  const people = usePeople(orgId);
  const groups = useGroups(orgId);
  const managers = useManagers(orgId, canEdit);
  const act = usePeopleActions(orgId);
  const guard = useDemoGuard();
  const toast = useToast();
  const [search, setSearch] = useState("");
  const [picked, setPicked] = useState<string[]>([]);
  const [asking, setAsking] = useState<{ id: string; group: string } | null>(null);
  const [removing, setRemoving] = useState<{ id: string; label: string; expected: string; stage: "type" | "choose" } | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [bulkGroup, setBulkGroup] = useState("");
  const [bulkRole, setBulkRole] = useState<RoleChoice>("member");

  const options = groups.data?.options ?? [];
  const managerOf = useMemo(() => new Map((Array.isArray(managers.data) ? managers.data : []).map((m) => [m.user_id, m])), [managers.data]);
  // email addresses are for admins and owners: a manager's list never shows one, whatever an answer holds
  const list = (Array.isArray(people.data) ? people.data : []).map((m) => (showEmails ? m : { ...m, email: null }));
  const rows = list.filter((m) => {
    const q = search.trim().toLowerCase();
    return !q || `${m.name ?? ""} ${m.email ?? ""} ${m.team_name ?? ""}`.toLowerCase().includes(q);
  });

  if (people.isPending) return <LoadingPanel shape="list" />;
  if (people.isError) return <ErrorPanel error={people.error} onRetry={() => void people.refetch()} />;
  if (list.length <= 1 && list.every((m) => m.role === "owner") && !search) {
    return <EmptyPanel title={PEOPLE.emptyTitle} why={PEOPLE.emptyWhy} />;
  }

  const roleOf = (m: Member): RoleChoice | "owner" => (m.role === "owner" ? "owner" : managerOf.has(m.user_id) && m.role === "member" ? "manager" : (m.role as RoleChoice));
  const fail = () => setProblem("That did not work. Nothing was changed. Try again.");
  const done = (text: string) => { setProblem(null); setMessage(text); toast({ message: text }); };

  const setRole = async (m: Member, to: RoleChoice, groupId?: string) => {
    if (guard()) return;
    setProblem(null);
    try {
      const was = roleOf(m);
      if (to === "manager") {
        if (m.role !== "member") await act.role.mutateAsync({ userId: m.user_id, role: "member" as CompanyRole });
        await act.makeManager.mutateAsync({ userId: m.user_id, groupId: groupId as string, already: was === "manager" });
      } else {
        if (was === "manager") await act.dropManager.mutateAsync(m.user_id);
        await act.role.mutateAsync({ userId: m.user_id, role: to as CompanyRole });
      }
      done(PEOPLE.roleSaved(who(m), PEOPLE.roleNames[to]));
    } catch { fail(); }
  };
  const onRole = (m: Member, to: RoleChoice) => {
    if (to === "manager") setAsking({ id: m.user_id, group: options[0]?.id ?? "" });
    else void setRole(m, to);
  };
  const place = async (m: Member, groupId: string) => {
    if (guard()) return;
    setProblem(null);
    try { await act.place.mutateAsync({ userId: m.user_id, teamId: groupId || null }); done(PEOPLE.placed(who(m), options.find((o) => o.id === groupId)?.path ?? PEOPLE.noGroup)); }
    catch { fail(); }
  };
  const applyBulk = async (kind: "group" | "role") => {
    const targets = list.filter((m) => picked.includes(m.user_id) && m.role !== "owner");
    for (const m of targets) { if (kind === "group") await place(m, bulkGroup); else if (bulkRole !== "manager") await setRole(m, bulkRole); }
    setPicked([]);
  };

  return (
    <section aria-label={PEOPLE.tabs.people} className="min-w-0" data-testid="people-table">
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <label className="sr-only" htmlFor="people-search">{PEOPLE.search}</label>
        <input id="people-search" type="search" placeholder={PEOPLE.search} value={search} onChange={(e) => setSearch(e.target.value)} className="min-w-0 flex-1 rounded-[10px] border border-rule bg-surface px-3 py-2 text-sm sm:max-w-xs" />
        <Explain id="people.search" about={PEOPLE.search} />
        <HintButton hint="people.invite" about={PEOPLE.inviteButton} size="md" variant="primary" onClick={onInvite}>{PEOPLE.inviteButton}</HintButton>
      </div>

      {canEdit && picked.length > 0 && (
        <div className="mb-3 flex flex-wrap items-center gap-2 rounded-[10px] border border-rule bg-surface-2 p-2 text-sm" role="group" aria-label={PEOPLE.selected(picked.length)}>
          <strong>{PEOPLE.selected(picked.length)}</strong>
          <select aria-label={PEOPLE.moveAll} value={bulkGroup} onChange={(e) => setBulkGroup(e.target.value)} className="rounded-[10px] border border-rule bg-surface px-2 py-1.5">
            <option value="">{PEOPLE.noGroup}</option>
            {options.map((o) => <option key={o.id} value={o.id}>{o.path}</option>)}
          </select>
          <HintButton hint="people.moveAll" about={PEOPLE.applyMove} onClick={() => void applyBulk("group")}>{PEOPLE.applyMove}</HintButton>
          <select aria-label={PEOPLE.roleAll} value={bulkRole} onChange={(e) => setBulkRole(e.target.value as RoleChoice)} className="rounded-[10px] border border-rule bg-surface px-2 py-1.5">
            {ROLE_ORDER.filter((r) => r !== "manager" && (r !== "admin" || canMakeAdmin)).map((r) => <option key={r} value={r}>{PEOPLE.roleNames[r]}</option>)}
          </select>
          <HintButton hint="people.roleAll" about={PEOPLE.applyRole} onClick={() => void applyBulk("role")}>{PEOPLE.applyRole}</HintButton>
        </div>
      )}

      <div className={`hidden gap-2 px-3 pb-1 text-xs font-semibold text-dim md:grid ${COLS}`}>
        <span />
        <span>{PEOPLE.nameCol}</span>
        <span className="flex items-center gap-1">{PEOPLE.groupCol}<Explain id="people.group" about={PEOPLE.groupCol} /></span>
        <span className="flex items-center gap-1">{PEOPLE.roleCol}<Explain id="people.role" about={PEOPLE.roleCol} /></span>
        <span className="flex items-center gap-1">{PEOPLE.statusCol}<Explain id="people.status" about={PEOPLE.statusCol} /></span>
        <span />
      </div>
      {rows.length === 0 && <p className="px-3 py-4 text-sm text-dim">{PEOPLE.noMatch}</p>}
      <ul className="flex flex-col gap-2">
        {rows.map((m) => {
          const r = roleOf(m);
          const isOwner = r === "owner";
          const editable = canEdit && !isOwner;
          return (
            <li key={m.user_id} data-person={who(m)} className="min-w-0 rounded-[10px] border border-rule px-3 py-2 text-sm">
              <div className={`grid min-w-0 grid-cols-1 items-center gap-2 ${COLS}`}>
                <span>{editable && <input type="checkbox" className="h-5 w-5" aria-label={PEOPLE.selectOne(who(m))} checked={picked.includes(m.user_id)} onChange={(e) => setPicked(e.target.checked ? [...picked, m.user_id] : picked.filter((x) => x !== m.user_id))} />}</span>
                <span className="min-w-0">
                  <span className="block break-all font-medium">{who(m)}</span>
                  {m.name && m.email && <span className="block break-all text-xs text-dim">{m.email}</span>}
                </span>
                {editable ? (
                  <select aria-label={`${PEOPLE.groupCol}: ${who(m)}`} value={m.team_id ?? ""} onChange={(e) => void place(m, e.target.value)} className="min-w-0 rounded-[10px] border border-rule bg-surface px-2 py-1.5">
                    <option value="">{PEOPLE.noGroup}</option>
                    {options.map((o) => <option key={o.id} value={o.id}>{o.path}</option>)}
                  </select>
                ) : <span className="text-dim">{m.team_name ?? (m.team_id ? PEOPLE.noGroup : "–")}</span>}
                {editable ? (
                  <select aria-label={`${PEOPLE.roleCol}: ${who(m)}`} value={r} onChange={(e) => onRole(m, e.target.value as RoleChoice)} className="min-w-0 rounded-[10px] border border-rule bg-surface px-2 py-1.5">
                    {ROLE_ORDER.map((x) => <option key={x} value={x} disabled={x === "admin" && r !== "admin" && !canMakeAdmin} title={x === "admin" && !canMakeAdmin ? PEOPLE.onlyOwnerAdmin : undefined}>{PEOPLE.roleNames[x]}</option>)}
                  </select>
                ) : <span className="text-dim">{PEOPLE.roleNames[r]}</span>}
                <span><Pill tone={m.connected ? "good" : "info"}>{m.connected ? PEOPLE.statusNames.connected : PEOPLE.statusNames.joined}</Pill></span>
                <span>{editable && <HintButton hint="people.remove" about={PEOPLE.remove} variant="ghost" aria-label={PEOPLE.removeWho(who(m))} onClick={() => setRemoving({ id: m.user_id, label: who(m), expected: m.email ?? who(m), stage: "type" })}>{PEOPLE.remove}</HintButton>}</span>
              </div>
              {asking?.id === m.user_id && (() => {
                // The groups may arrive after the question opens: until one is chosen, the first one shown counts.
                const chosen = asking.group || options[0]?.id || "";
                return (
                <div role="group" aria-label={PEOPLE.managerAsk} className="mt-2 flex flex-wrap items-center gap-2 rounded-[10px] bg-surface-2 p-2">
                  <label htmlFor={`mg-${m.user_id}`} className="text-sm font-semibold">{PEOPLE.managerAsk}</label>
                  <Explain id="people.manager" about={PEOPLE.managerAsk} />
                  <select id={`mg-${m.user_id}`} value={chosen} onChange={(e) => setAsking({ id: m.user_id, group: e.target.value })} className="min-w-0 rounded-[10px] border border-rule bg-surface px-2 py-1.5">
                    {options.map((o) => <option key={o.id} value={o.id}>{o.path}</option>)}
                  </select>
                  <Button size="sm" variant="primary" disabled={!chosen} onClick={() => { const g = chosen; setAsking(null); void setRole(m, "manager", g); }}>{PEOPLE.managerSave}</Button>
                  <Button size="sm" variant="ghost" onClick={() => setAsking(null)}>{PEOPLE.cancel}</Button>
                </div>
                );
              })()}
            </li>
          );
        })}
      </ul>

      {removing?.stage === "type" && (
        <TypedConfirm label={PEOPLE.removeWho(removing.label)} expected={removing.expected} confirmLabel={PEOPLE.removeNext} cancelLabel={PEOPLE.removeBack} ignoreCase onCancel={() => setRemoving(null)} onConfirm={() => { if (guard()) return setRemoving(null); setRemoving({ ...removing, stage: "choose" }); }}>{PEOPLE.removeAsk}</TypedConfirm>
      )}
      {removing?.stage === "choose" && (
        <DepartureDialog who={removing.label} onCancel={() => setRemoving(null)} onDepart={(space) => act.depart.mutateAsync({ userId: removing.id, space })} />
      )}
      {problem && <p role="alert" className="mt-2 text-sm text-bad">{problem}</p>}
      {message && <p role="status" className="mt-2 text-sm text-ok">{message}</p>}
      <p className="mt-3 text-[13px] text-dim">{canEdit ? PEOPLE.footer : PEOPLE.managerFooter}</p>
    </section>
  );
}
