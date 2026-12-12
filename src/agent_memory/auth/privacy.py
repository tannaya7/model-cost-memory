"""The company privacy notice, its recorded acknowledgment, the optional self-declared job role, and the role rollup.

What this is and is not
- The notice tells people in a company what the account records, who can see it, how long it is kept and how access is
  checked. The text is built from the same permission table the server enforces and from the product's real defaults, so
  it cannot drift from what the code does (a test checks this).
- Acknowledging it records which version a person was shown and when. That is proof the notice was shown. It is not a
  consent, and neither it nor anything here is a statement that any law is met. The company decides why it uses this data.
- A job role is chosen by the person themselves from a short fixed list, or left empty. It is never inferred from an
  email address or a title, never shown next to a name, and never used for access, budgets, model ranking, evaluation
  or any decision about a person. It is cleared when the membership ends.
- The rollup shows only how many members declared each role, only for groups of MIN_GROUP or more, and nothing at all
  while the company has fewer than MIN_GROUP members. Five is our design choice, not a legal or industry standard.
  Usage by role lives on the Breakdown page (auth/portal_analytics.py), through the disclosure engine, for people who joined or
  counted their usage. Member-level spend for admins is never offered.
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import get_session
from ..models import Membership, OrgEvent, OrgNoticeAck, Organisation, User
from ..schemas import (
    JobRolePut, NoticeAck, CompanyNoticeOut, NoticeSection, RollupGroup, RollupOut, YouInCompany,
)
from .access import current_user
from .orgs import _require_role
from . import privacy_mode
from .permissions import matrix, role_can

router = APIRouter(tags=["privacy"])

from ..insights.disclosure_params import DEFAULT_PARAMS, MIN_K_FLOOR, SMALL_COMPANY_PARAMS  # noqa: E402

NOTICE_VERSION = "company-notice-4"
MIN_GROUP = DEFAULT_PARAMS.k  # our design choice, not a standard; the number lives in insights/disclosure_params.py
HOLD_DAYS = DEFAULT_PARAMS.hold_days
TOP1_PERCENT = int(DEFAULT_PARAMS.dominance_top1 * 100)
TOP2_PERCENT = int(DEFAULT_PARAMS.dominance_top2 * 100)
SMALL_K = SMALL_COMPANY_PARAMS.k
SMALL_HOLD_DAYS = SMALL_COMPANY_PARAMS.hold_days
DEFAULT_RETENTION_DAYS = 30
MAX_RETENTION_DAYS = 90
JOB_ROLES = {
    "engineering": "Engineering", "product": "Product", "data_science": "Data science", "operations": "Operations",
    "support": "Support", "finance": "Finance", "legal": "Legal", "other": "Other",
}


def _roles_with(permission: str) -> str:
    rows = {r["permission"]: r["roles"] for r in matrix()["project"] + matrix()["company"]}
    return ", ".join(rows[permission])


def mode_paragraph(mode: str = "protected", k: int | None = None, pending_k: int | None = None) -> list[str]:
    """What applies in THIS company, from the same constants the engine uses: the minimum, the one-person rule, rounding and the wait."""
    out: list[str] = []
    if mode == "small":
        p = SMALL_COMPANY_PARAMS
        out.append(
            f"Your company uses Small company mode. A group's figures are shown only when {k or p.k} or more people count toward it "
            f"({MIN_K_FLOOR} is the lowest it can ever be). Figures are rounded to {p.round_sig} significant figures, hidden when one person "
            f"makes up more than {int(p.dominance_top1 * 100)} in 100 of them (more than {int(p.dominance_top2 * 100)} in 100 for two together), "
            f"shown one calendar week at a time, and held back for {p.hold_days} days after anyone joins, leaves or moves. "
            f"{k or p.k} is a setting your owner chose, not a legal or industry standard.")
    else:
        out.append(f"Your company uses Protected groups: {MIN_GROUP} or more people must count toward a group before its figures show, "
                   f"and figures are held back for {HOLD_DAYS} days after anyone joins, leaves or moves.")
    if pending_k is not None:
        p = SMALL_COMPANY_PARAMS
        out.append(
            f"Your company owner has asked to switch to Small company mode. It would show figures for groups of {pending_k} or more people, "
            f"rounded to {p.round_sig} significant figures, hidden when one person makes up more than {int(p.dominance_top1 * 100)} in 100, "
            f"and held back for {p.hold_days} days after anyone joins, leaves or moves. It starts only after everyone has accepted this notice "
            "(or after the days your owner allowed). Until then the stricter settings stay in force.")
    return out


def notice_sections(mode: str = "protected", k: int | None = None, pending_k: int | None = None) -> list[NoticeSection]:
    """The notice, generated from the real permission table and defaults. `mode` is the mode this company uses now."""
    sections = _notice_sections()
    for s in sections:
        if s.heading.startswith("Small groups are never shown"):
            s.body = mode_paragraph(mode, k, pending_k) + s.body
    return sections


def _notice_sections() -> list[NoticeSection]:
    return [
        NoticeSection(heading="What the account records", body=[
            "For each AI call your company's apps send: the time, the model name, token counts, a list-price cost, the AI task "
            "and project it belongs to, whether its answer passed a check, and optional labels the app adds (an agent name, a task id).",
            f"Prompt and answer text and tool calls are stored only if the app sends them. They are kept for each project's retention "
            f"period (default {DEFAULT_RETENTION_DAYS} days, an admin can change it, never more than {MAX_RETENTION_DAYS}) and then deleted. The numbers stay.",
        ]),
        NoticeSection(heading="What it does not record", body=[
            "No individual employee identity is attached to a call, so there is no spend, usage or ranking for any one person, "
            "and no administrator can see one. If that ever changes, you will be told first and this notice will be updated.",
        ]),
        NoticeSection(heading="Who can see what", body=[
            f"Numbers (counts, tokens, list-price cost) for the projects you can open: {_roles_with('metrics.view')}.",
            f"Prompt and answer text of those projects: {_roles_with('content.view')} only. Viewers do not see text. "
            "Administrators and owners cannot read prompts, answers or tool calls in any screen, file or export of the app. "
            "A project's recording key can read the stored text only when that project's setting for it is on (it is off for new projects), "
            "because some applications need that. "
            "An administrator can replace a project's key, and every replacement is written to the audit trail.",
            f"Settings, project keys, people and the audit trail: {_roles_with('settings.view')}. "
            "The company overview shows counts and cost only, never text and never people.",
            "Labels such as task and agent names are set by the app, not verified, and are not suitable for charging anyone.",
            "Usage by group and role: an administrator can see how many AI calls, tokens and list-price cost each group of your company "
            "uses, and how that splits by the job role people chose. A manager sees the same only for their own group and the groups inside it. "
            "Nobody sees figures for one person. Only you see your own numbers.",
        ]),
        NoticeSection(heading="Small groups are never shown on their own", body=[
            f"A group's figures are shown only when {MIN_GROUP} or more people count toward it. For a group's own projects, the people "
            f"counted are the members an administrator put in that group. If a group is smaller, its figures are added to the group above it "
            f"and shown there as \"Other small groups\". {MIN_GROUP} is our own design choice, not a legal or industry standard.",
            f"Figures are also hidden when one person, or one project, makes up more than {TOP1_PERCENT} in 100 of them "
            f"(more than {TOP2_PERCENT} in 100 for two together), and for {HOLD_DAYS} days after anyone joins, leaves, moves "
            "or switches counting on or off, so nobody can work out one person's use by comparing figures. We hide figures and stop "
            "people subtracting one shown figure from another. We do not call this anonymous: someone who already knows who sits in a "
            "small group may still guess.",
            f"If your owner chooses Small company mode, groups of {SMALL_K} or more can show figures. That is weaker privacy, so figures are then "
            f"rounded, hidden when one person makes up more than {int(SMALL_COMPANY_PARAMS.dominance_top1 * 100)} in 100, held for {SMALL_HOLD_DAYS} days, "
            "and shown one calendar week at a time. You will be shown a new version of this notice before it starts. "
            f"No group ever shows with fewer than {MIN_K_FLOOR} people.",
        ]),
        NoticeSection(heading="Your personal space and the join command", body=[
            "Your personal projects are private to you. Counting a personal project's totals toward your group is optional, "
            "is off until you switch it on, and can be switched off at any time. Only totals are counted, never text.",
            "If you join your company with the join command, your own AI calls, models and cost are counted toward your group, added to other "
            "people's, and nobody sees them as yours. This is the same as switching counting on. You can turn it off on the website at any time. "
            "Turning it off stops future counting; totals already added to past figures cannot be taken apart.",
        ]),
        NoticeSection(heading="Why, who is responsible, how long", body=[
            "Purpose: to show how much AI your company uses and which plan size fits each group. Your company decides why it uses this data and is "
            "responsible for it; this product only records and shows it as described here.",
            f"Retention: text is deleted after each project's retention period (default {DEFAULT_RETENTION_DAYS} days, never more than {MAX_RETENTION_DAYS}). Totals are kept as numbers.",
            "Questions or requests about this notice: contact your company administrator [contact line to be filled in by your company].",
        ]),
        NoticeSection(heading="Optional job role", body=[
            "You may say what kind of work you do from a short list, or leave it empty. Only you can set or clear it. "
            "It is never guessed from your email or title and is not shown next to your name.",
            f"Administrators see how many members chose each role, and the usage of the people who chose it, only for roles with {MIN_GROUP} or more "
            "people who count their usage. The usage covers only people who joined with the join command or switched counting on, because "
            f"calls from company project keys have no person attached. {MIN_GROUP} is our own design choice, not a legal or industry standard. "
            "It is never used for access, budgets, model ranking or evaluating anyone.",
        ]),
        NoticeSection(heading="How access is checked and recorded", body=[
            "Every request is checked on the server against your current role. Changes by administrators (invites, role changes, "
            "removals, project settings, key replacements) are written to the company's audit trail with who and when, never with content.",
            "Reading prompt or answer text is not logged one view at a time.",
        ]),
        NoticeSection(heading="Your acknowledgment", body=[
            "If you acknowledge this notice we record which version you were shown and when. That is a record that it was shown to you. "
            "It is not your consent, and it is not a statement that any law or contract is met. Your company decides why it uses this data, "
            "so ask them if you have questions.",
        ]),
        NoticeSection(heading="If you leave", body=[
            "Your access ends at once and your job role is cleared. The company keeps its projects and the calls recorded in them. "
            "An administrator then chooses what happens to your personal project's counted totals: delete them, keep them as anonymous "
            "group totals, or hand the numbers over with all text removed. The company's project keys you could have seen are replaced.",
            "To leave yourself, use Leave on the Company page. To delete your account and your personal projects, use Settings. "
            "The record that you acknowledged a notice is kept with the company's records, and removed if you delete your account.",
        ]),
    ]


async def _acknowledged(session: AsyncSession, org_id: uuid.UUID, user_id: uuid.UUID, version: str | None = None):
    version = version or await privacy_mode.effective_version(session, org_id)
    return (await session.execute(select(OrgNoticeAck).where(
        OrgNoticeAck.org_id == org_id, OrgNoticeAck.user_id == user_id, OrgNoticeAck.version == version))).scalar_one_or_none()


@router.get("/v1/organisations/{org_id}/notice", response_model=CompanyNoticeOut)
async def get_notice(org_id: uuid.UUID, user: User = Depends(current_user), session: AsyncSession = Depends(get_session)) -> CompanyNoticeOut:
    """The company's privacy notice as it applies to you, whether you have acknowledged this version, and (for admins) how many have."""
    role = await _require_role(session, user, org_id, "notice.view")
    await privacy_mode.settle(session, org_id)
    org = await session.get(Organisation, org_id)
    pending = await privacy_mode.pending_change(session, org_id)
    version = privacy_mode.version_for(org, pending)
    ack = await _acknowledged(session, org_id, user.user_id, version)
    counts = None
    if role_can(role, "notice.view_status"):
        done, members = await privacy_mode.counts(session, org_id, version)
        counts = {"acknowledged": done, "members": members}
    return CompanyNoticeOut(version=version, sections=notice_sections(org.privacy_mode, int(org.min_group), int(pending.min_group) if pending else None),
                     min_group_size=int(org.min_group),
                     acknowledged=ack is not None, acknowledged_at=ack.acknowledged_at if ack else None,
                     required_for_access=False, status_counts=counts)


@router.post("/v1/organisations/{org_id}/notice/ack", response_model=CompanyNoticeOut)
async def acknowledge_notice(org_id: uuid.UUID, body: NoticeAck, user: User = Depends(current_user),
                             session: AsyncSession = Depends(get_session)) -> CompanyNoticeOut:
    """Record that you were shown this version. Only for yourself, only for the current version. Access does not depend on it."""
    await _require_role(session, user, org_id, "notice.acknowledge")
    version = await privacy_mode.effective_version(session, org_id)
    if body.version != version:
        raise HTTPException(409, "The notice has a newer version. Read it and acknowledge that one.")
    if await _acknowledged(session, org_id, user.user_id, version) is None:
        session.add(OrgNoticeAck(org_id=org_id, user_id=user.user_id, version=version))
        session.add(OrgEvent(org_id=org_id, actor_user_id=user.user_id, action="notice_acknowledged",
                             detail={"version": version}))
        await session.commit()
        await privacy_mode.settle(session, org_id)
    return await get_notice(org_id, user, session)


@router.get("/v1/organisations/{org_id}/me", response_model=YouInCompany)
async def me_in_company(org_id: uuid.UUID, user: User = Depends(current_user), session: AsyncSession = Depends(get_session)) -> YouInCompany:
    """Your own role, job role and notice state in this company. Nobody else's."""
    role = await _require_role(session, user, org_id, "notice.view")
    m = await session.get(Membership, (org_id, user.user_id))
    version = await privacy_mode.effective_version(session, org_id)
    return YouInCompany(role=role, job_role=m.job_role, job_roles=JOB_ROLES,
                        notice_version=version, notice_acknowledged=await _acknowledged(session, org_id, user.user_id, version) is not None)


@router.put("/v1/organisations/{org_id}/me/job-role", response_model=YouInCompany)
async def set_job_role(org_id: uuid.UUID, body: JobRolePut, user: User = Depends(current_user),
                       session: AsyncSession = Depends(get_session)) -> YouInCompany:
    """Say what kind of work you do, or clear it (null). Always your own: nothing in the request can name someone else."""
    await _require_role(session, user, org_id, "profile.edit_own")
    m = await session.get(Membership, (org_id, user.user_id))
    m.job_role = body.job_role
    await session.commit()
    return await me_in_company(org_id, user, session)


@router.get("/v1/organisations/{org_id}/rollups", response_model=RollupOut)
async def rollups(org_id: uuid.UUID, user: User = Depends(current_user), session: AsyncSession = Depends(get_session)) -> RollupOut:
    """How many members declared each job role, for groups of MIN_GROUP or more only. No names, no spend, no usage."""
    await _require_role(session, user, org_id, "rollups.view")
    rows = (await session.execute(select(Membership.job_role, func.count()).where(
        Membership.org_id == org_id, Membership.status == "active").group_by(Membership.job_role))).all()
    members = sum(int(n) for _, n in rows)
    declared = sum(int(n) for r, n in rows if r is not None)
    if members < MIN_GROUP:
        return RollupOut(min_group_size=MIN_GROUP, members=members, shown=False, groups=[], not_shown=members,
                         reason=f"A breakdown appears once the company has at least {MIN_GROUP} members, so that no one can be picked out. "
                                f"{MIN_GROUP} is our own design choice, not a standard.",
                         usage_by_role=None, usage_by_role_note=_USAGE_NOTE)
    groups = sorted(((r, int(n)) for r, n in rows if r is not None and int(n) >= MIN_GROUP), key=lambda g: (-g[1], g[0]))
    shown_total = sum(n for _, n in groups)
    return RollupOut(
        min_group_size=MIN_GROUP, members=members, shown=bool(groups),
        groups=[RollupGroup(job_role=r, label=JOB_ROLES[r], members=n) for r, n in groups],
        not_shown=members - shown_total,
        reason=(f"Groups smaller than {MIN_GROUP} are not shown, and neither are members who chose no role. "
                f"{MIN_GROUP} is our own design choice, not a standard.") + (
                    "" if groups else " No role has that many members yet."),
        declared_share=round(declared / members, 3) if members else None,
        usage_by_role=None, usage_by_role_note=_USAGE_NOTE)


_USAGE_NOTE = (f"Usage by role is not available on this page. It is on the Breakdown page, by role, and shows only for roles with {MIN_GROUP} or more "
               "people who count their usage. It never shows one person, and it leaves out calls from company project keys, which have no person.")
