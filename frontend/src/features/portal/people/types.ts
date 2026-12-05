/** Shapes for People, invites and the bulk invite, written from auth/portal_schemas.py (MANAGERS, INVITES AND JOIN, TREE).
 *  Where a shape here differs from the frozen contract, a comment says so. */
import type { Invite, Member as BaseMember } from "../../../shared/api/types";

/** One group of the company layout as the server sends it (TreeNodeOut). */
export type ApiGroup = {
  group_id: string;
  parent_id: string | null;
  name: string;
  kind: string | null;
  depth: number;
  position: number;
  plan_name: string | null;
  status: string;
};
export type ApiTree = { groups: ApiGroup[]; your_group_id: string | null; can_edit: boolean; note: string };

/** A person in the list. `connected` is NOT in the frozen contract yet: the UX spec calls for it as a new member field.
 *  The screen works without it (the status then reads Joined). Managers come from GET managers. */
export type Member = BaseMember & { connected?: boolean | null };

/** An invite row. `group_name` is not in InviteOut yet (the spec shows a Group column): shown as "No group" when absent. */
export type InviteRow = Invite & { group_name?: string | null; team_id?: string | null };

export type ManagerRow = { user_id: string; name: string | null; group_id: string; group_name: string };

export type InviteRole = "member" | "viewer" | "admin";
export type BulkRowIn = { email: string; role: InviteRole; group_id: string | null };
export type BulkResultCode = "invited" | "already_invited" | "already_member" | "bad_email" | "not_allowed" | "no_such_group" | "limit_reached";
/** `invite_id` and `link` are NOT in the frozen BulkInviteResult. The "Copy link" buttons after making invites need one of them;
 *  without them the result list sends people to the Invites tab (nothing breaks). */
export type BulkResult = { row: number; result: BulkResultCode; message: string; invite_id?: string | null; link?: string | null };
export type BulkOut = { dry_run: boolean; results: BulkResult[] };

export type InviteLink = { link: string | null; expires_at: string | null };

export type KeyToReview = { project_id: string; name: string | null };
export type KeysToReview = { event_id: string; at: string; reason: string; person?: string | null; projects: KeyToReview[] };

export type OnboardingBand = "none" | "some" | "all";
export type OnboardingGroup = { group_id: string; group_name: string; invited: OnboardingBand; joined: OnboardingBand; connected: OnboardingBand };
/** The frozen answer has only bands ("none", "some", "all"). The spec says numbers show when 5 or more were invited:
 *  the optional `*_count` fields are used only when the server sends them, and never for a small group. */
export type OnboardingOutRow = OnboardingGroup & { invited_count?: number | null; joined_count?: number | null; connected_count?: number | null; first_call?: boolean | null };
export type OnboardingOut = { groups: OnboardingOutRow[] };

/** A group for a drop-down: its place in the layout, written "Tech > Platform". */
export type GroupOption = { id: string; name: string; path: string; depth: number };

export function groupOptions(groups: ApiGroup[]): GroupOption[] {
  const byParent = new Map<string | null, ApiGroup[]>();
  const ids = new Set(groups.map((g) => g.group_id));
  for (const g of groups) {
    // A manager never gets the group above their own, so such a group is a top of the list.
    const parent = g.parent_id && ids.has(g.parent_id) ? g.parent_id : null;
    byParent.set(parent, [...(byParent.get(parent) ?? []), g]);
  }
  const out: GroupOption[] = [];
  const walk = (parent: string | null, trail: string[]) => {
    const kids = (byParent.get(parent) ?? []).slice().sort((a, b) => a.position - b.position || a.name.localeCompare(b.name));
    for (const g of kids) {
      const path = [...trail, g.name];
      out.push({ id: g.group_id, name: g.name, path: path.join(" > "), depth: path.length });
      walk(g.group_id, path);
    }
  };
  walk(null, []);
  return out;
}
