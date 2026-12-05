import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Button, Panel, Segmented } from "../../../ui/primitives";
import { PEOPLE } from "../copy";
import { ScreenHeader } from "../shared/ScreenHeader";
import { NotAllowedPanel } from "../shared/StatePanels";
import { usePortal } from "../shell/context";
import { BulkInvite } from "./BulkInvite";
import { InvitesPanel } from "./InvitesPanel";
import { KeysBanner } from "./KeysBanner";
import { PeopleTable } from "./PeopleTable";
import { RolesMatrix } from "./RolesMatrix";
import { useGroups, useInviteRows } from "./hooks";
import type { InviteRole } from "./types";

type Tab = "people" | "invites" | "roles";
const TABS: Tab[] = ["people", "invites", "roles"];

/** Screen G: People, Invites, Roles. For owners and admins (everything) and managers (their own part, read only plus invites).
 *  Employees and viewers do not get this screen. */
export function PeopleScreen() {
  const { orgId, role, demo } = usePortal();
  const [params, setParams] = useSearchParams();
  const [inviting, setInviting] = useState(false);
  const allowed = role === "owner" || role === "admin" || role === "manager";
  const canEdit = role === "owner" || role === "admin";
  const groups = useGroups(orgId, allowed);
  const invites = useInviteRows(orgId, canEdit);
  if (!allowed) {
    return (
      <div className="flex min-w-0 flex-col gap-5" data-screen="people">
        <ScreenHeader screen="people" />
        <NotAllowedPanel />
      </div>
    );
  }
  const raw = params.get("tab") ?? "people";
  const tab: Tab = (TABS as string[]).includes(raw) ? (raw as Tab) : "people";
  const waiting = Array.isArray(invites.data) ? invites.data.filter((i) => i.state === "pending").length : 0;
  const roles: InviteRole[] = canEdit ? (role === "owner" ? ["member", "viewer", "admin"] : ["member", "viewer"]) : ["member", "viewer"];
  const setTab = (t: Tab) => setParams((p) => { const n = new URLSearchParams(p); n.set("tab", t); return n; }, { replace: true });

  return (
    <div className="flex min-w-0 flex-col gap-5" data-screen="people">
      <ScreenHeader screen={role === "manager" ? "manager" : "people"} title={PEOPLE.title} subtitle={role === "manager" ? "For managers: the people in your group and invites into it. Names and places only." : undefined}
        actions={<Button variant="primary" onClick={() => setInviting((v) => !v)} aria-expanded={inviting}>{inviting ? PEOPLE.closeInvite : PEOPLE.inviteButton}</Button>} />
      <KeysBanner orgId={orgId} enabled={canEdit && !demo} />
      {inviting && (
        <Panel className="p-4" aria-label={PEOPLE.inviteButton}>
          <BulkInvite orgId={orgId} groups={groups.data?.options ?? []} demo={demo} roles={roles} />
        </Panel>
      )}
      <div className="min-w-0 max-w-full overflow-x-auto">
        <Segmented<Tab> label={PEOPLE.tabsLabel} value={tab} onChange={setTab} options={[
          { value: "people", label: PEOPLE.tabs.people },
          { value: "invites", label: PEOPLE.tabs.invites, count: waiting },
          { value: "roles", label: PEOPLE.tabs.roles },
        ]} />
      </div>
      {tab === "people" && <PeopleTable orgId={orgId} canEdit={canEdit && !demo} canMakeAdmin={role === "owner"} onInvite={() => setInviting(true)} showEmails={role !== "manager"} />}
      {tab === "invites" && <InvitesPanel orgId={orgId} />}
      {tab === "roles" && <RolesMatrix />}
    </div>
  );
}
