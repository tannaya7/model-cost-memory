"""Sign-in and project ownership routes (technical plan 3.3, added 12 Oct).

    GET  /auth/config               what sign-in this server offers
    GET  /auth/google/login         start Google sign-in (?next=/path to come back to)
    GET  /auth/google/callback      finish it: create or update the user, set the session cookie
    POST /auth/dev/login            development only (DEV_LOGIN=true): sign in as an email, no Google
    POST /auth/logout               end the session
    GET  /v1/me                     the signed-in user
    GET  /v1/projects               the user's own projects; POST creates one and returns its key once
    GET  /v1/projects/{id}          one of them; PATCH changes name, webhook, re-test cap and switch
    POST /v1/projects/{id}/key      a new project key, shown once; the old one stops working
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime
from decimal import Decimal

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import RedirectResponse, Response
from sqlalchemy import Text, cast, delete, func, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import get_settings
from ..db import get_session
from ..entitlements import entitlements
from ..insights.projection import is_timezone
from ..ingest import stored_run_id
from ..models import Job, PlanRequest, Project, RecommendationSummary, Run, TaskSummary, User
from ..projects import ProjectExists, create_project, rotate_key, slug_for
from ..recommend.summary import summary_host
from ..retention import delete_job, delete_project
from . import portal_domains
from ..schemas import AdminPlanRequestOut, AuthConfig, PlanRequestOut, DevLogin, ProjectCreate, PlanSwitch, ProjectCreated, ProjectKey, ProjectOut, JobDeleted, ProjectPatch, ToolInputsDeleted, UiFlagsPatch, UserOut
from ..alerts.notifier import retry_given_up_alerts
from ..alerts.webhook_store import (
    WebhookUnreadable, get_secret, get_url, has_url, mask_secret, mask_url, set_secret, set_url)
from ..security import generate_webhook_secret
from ..urls import UnsafeUrl, check_outbound
from .access import current_user, optional_user, owned_project, role_in
from .orgs import audit_project, delete_account
from .permissions import role_can

MAX_PROJECTS_PER_USER = 50  # generous: a person has a handful; this stops runaway creation

log = logging.getLogger("agent_memory.auth")
router = APIRouter()
_oauth = None


def _google():
    """The authlib client, registered on first use from the settings of the moment."""
    global _oauth
    settings = get_settings()
    if not (settings.google_client_id and settings.google_client_secret):
        raise HTTPException(404, "Google sign-in is not configured on this server")
    if _oauth is None:
        from authlib.integrations.starlette_client import OAuth

        _oauth = OAuth()
        _oauth.register(
            "google", client_id=settings.google_client_id, client_secret=settings.google_client_secret,
            server_metadata_url="https://accounts.google.com/.well-known/openid-configuration",
            # PKCE (S256) on top of the client secret; authlib also sends and checks the state and the nonce,
            # and verifies the ID token's signature, issuer, audience and expiry against Google's published keys.
            client_kwargs={"scope": "openid email profile", "code_challenge_method": "S256"},
        )
    return _oauth.google


async def _sign_in(request: Request, session: AsyncSession, sub: str, email: str, name: str | None,
                   picture: str | None) -> User:
    values = {"google_sub": sub, "email": email, "name": name, "picture_url": picture}
    user_id = (
        await session.execute(
            insert(User).values(**values)
            .on_conflict_do_update(index_elements=["google_sub"], set_={"email": email, "name": name,
                                                                         "picture_url": picture})
            .returning(User.user_id)
        )
    ).scalar_one()
    await session.commit()
    request.session.clear()
    request.session["user_id"] = str(user_id)
    request.session["epoch"] = await session.scalar(select(User.session_epoch).where(User.user_id == user_id))
    log.info("signed in", extra={"user_id": str(user_id)})
    return await session.get(User, user_id)


def _safe_next(path: str | None) -> str:
    """Only paths on this site, so the sign-in cannot be used to redirect elsewhere."""
    if not path or not path.startswith("/") or path.startswith("//") or "\\" in path:
        return "/"  # a backslash is read as a slash by browsers, so "/\\evil.example" would leave the site
    return "/" if any(ord(c) < 32 or ord(c) == 127 for c in path) else path


@router.get("/auth/config", response_model=AuthConfig, tags=["auth"])
async def auth_config() -> AuthConfig:
    s = get_settings()
    return AuthConfig(google=bool(s.google_client_id and s.google_client_secret), dev_login=s.dev_login,
                      demo_project_id=s.demo_project_id or None, auto_replays=s.auto_replays)


@router.get("/auth/google/login", tags=["auth"])
async def google_login(request: Request, next: str | None = None, switch: bool = False):
    """Send the person to Google. With `switch`, Google always shows its account chooser, so a person with two emails can pick the
    other one. Nothing is signed out here: the new sign-in replaces this browser's session, and other devices stay as they are."""
    google = _google()
    request.session["next"] = _safe_next(next)
    extra = {"prompt": "select_account"} if switch else {}
    return await google.authorize_redirect(request, f"{get_settings().public_url}/auth/google/callback", **extra)


@router.get("/auth/google/callback", tags=["auth"])
async def google_callback(request: Request, session: AsyncSession = Depends(get_session)):
    google = _google()
    try:
        token = await google.authorize_access_token(request)
    except Exception as exc:  # authlib raises several types for a cancelled or tampered sign-in
        log.warning("google sign-in failed: %s", type(exc).__name__)
        return RedirectResponse(f"{get_settings().public_url}/signin?error=google", status_code=303)
    info = token.get("userinfo") or {}
    if not info.get("sub") or not info.get("email"):
        return RedirectResponse(f"{get_settings().public_url}/signin?error=google", status_code=303)
    # Invites and company access are tied to the email address, so only an address Google says it has verified counts.
    if info.get("email_verified") not in (True, "true"):
        log.warning("google sign-in refused: email not verified")
        return RedirectResponse(f"{get_settings().public_url}/signin?error=unverified", status_code=303)
    next_path = _safe_next(request.session.get("next"))
    user = await _sign_in(request, session, info["sub"], info["email"], info.get("name"), info.get("picture"))
    try:  # a company that proved this address's domain and switched joining on adds the person (only for a provider-verified address)
        await portal_domains.join_by_domain(session, user, True)
    except Exception:
        await session.rollback()
        log.exception("join by domain failed")
    return RedirectResponse(f"{get_settings().public_url}{next_path}", status_code=303)


@router.post("/auth/dev/login", response_model=UserOut, tags=["auth"])
async def dev_login(body: DevLogin, request: Request, session: AsyncSession = Depends(get_session)) -> UserOut:
    """Local development only: sign in as any email. Off unless DEV_LOGIN=true."""
    if not get_settings().dev_login:
        raise HTTPException(404, "Not available")
    user = await _sign_in(request, session, f"dev:{body.email.lower()}", body.email.lower(), body.name, None)
    return UserOut.model_validate(user)


@router.post("/auth/logout", status_code=204, tags=["auth"])
async def logout(request: Request, session: AsyncSession = Depends(get_session), user: User | None = Depends(optional_user)) -> None:
    """End this session and every copy of its cookie: the counter rises, so a cookie someone else holds stops working too. The same
    counter signs the person out on their other devices; they sign in again there."""
    if user is not None:
        await session.execute(update(User).where(User.user_id == user.user_id).values(session_epoch=User.session_epoch + 1))
        await session.commit()
        log.info("signed out", extra={"user_id": str(user.user_id)})
    request.session.clear()


@router.get("/v1/me", response_model=UserOut, tags=["auth"])
async def me(user: User = Depends(current_user)) -> UserOut:
    return UserOut.model_validate(user)


@router.patch("/v1/me/ui-flags", response_model=UserOut, tags=["auth"])
async def patch_ui_flags(
    body: UiFlagsPatch, user: User = Depends(current_user), session: AsyncSession = Depends(get_session)
) -> UserOut:
    """Remember which first-visit guides this person has seen. Only tour_seen and first_results_seen, as
    true or false; any other key or value is refused. Only the flags sent change."""
    user.ui_flags = {**(user.ui_flags or {}), **body.model_dump(exclude_none=True)}
    await session.commit()
    return UserOut.model_validate(user)


def can_switch_plan(user: User | None) -> bool:
    """Only the server owner's own accounts (ADMIN_EMAILS) may move a project between free and pro."""
    return user is not None and (user.email or "").strip().lower() in get_settings().admin_email_set


def _masked(p: Project, read) -> str | None:
    try:
        return read(p)
    except WebhookUnreadable:
        return None


def _project_out(p: Project, role: str = "owner", user: User | None = None, secret_once: str | None = None) -> ProjectOut:
    """A project as the caller may see it: below admin, the webhook address and secret and the key prefix are left out.
    The webhook address and secret are always masked (host and last four characters); `secret_once` is the full secret, passed
    only in the response to the save that created it."""
    details = role_can(role, "settings.view")
    return ProjectOut(
        project_id=p.project_id, plan=p.plan or "free", entitlements=entitlements(p.plan), can_switch_plan=can_switch_plan(user), plan_notice=p.plan_notice,
        organisation_id=p.organisation_id, role=role, slug=p.slug, name=p.name or p.project_id,
        webhook_url=mask_url(_masked(p, get_url)) if details else None,
        webhook_secret=mask_secret(_masked(p, get_secret)) if details else None,
        webhook_secret_once=secret_once if details else None,
        text_readable_by_key=bool(p.text_readable_by_key or p.key_text_grandfathered) if details else False,
        key_text_grandfathered=bool(p.key_text_grandfathered and not p.text_readable_by_key) if details else False, retest_monthly_cap_usd=float(p.retest_monthly_cap_usd),
        retest_allowed=p.retest_allowed, key_prefix=p.key_prefix if details else None, created_at=p.created_at,
        content_retention_days=p.content_retention_days,
        monthly_budget_usd=float(p.monthly_budget_usd) if p.monthly_budget_usd is not None else None,
        store_tool_arguments=bool(p.store_tool_arguments),
        billing_mode=p.billing_mode or "per_use",
        plan_fee_usd_month=float(p.plan_fee_usd_month) if p.plan_fee_usd_month is not None else None,
        budget_timezone=p.budget_timezone or "UTC",
        budget_alert_levels=sorted(p.budget_alert_levels) if p.budget_alert_levels is not None else [85, 95],
        budget_alert_projected=bool(p.budget_alert_projected) if p.budget_alert_projected is not None else True,
        budget_alert_webhook=bool(p.budget_alert_webhook),
        notice_alert_webhook=bool(p.notice_alert_webhook),
        ai_summary_consent=bool(p.ai_summary_consent), auto_retests=bool(p.auto_retests),
        ai_summary_host=summary_host(),
    )


@router.get("/v1/projects", response_model=list[ProjectOut], tags=["projects"])
async def list_projects(
    workspace: str | None = Query(default=None, description="A company id; leave out for your personal projects"),
    user: User = Depends(current_user), session: AsyncSession = Depends(get_session),
):
    """The projects in one workspace: your personal ones by default, or those of a company you are in."""
    if workspace is None or workspace == "personal":
        where, role = (Project.owner_user_id == user.user_id) & Project.organisation_id.is_(None), "owner"
    else:
        try:
            org_id = uuid.UUID(workspace)
        except ValueError:
            raise HTTPException(404, "No such company among yours")
        role = await role_in(session, user.user_id, org_id)
        if role is None:
            raise HTTPException(404, "No such company among yours")
        where = Project.organisation_id == org_id
        from .scope import visible_group_ids  # late: scope imports access
        visible = await visible_group_ids(session, user, org_id)
        if visible is not None:  # a manager lists only the projects in their own part of the company, read-only (auth/scope.py)
            where = where & Project.team_id.in_(visible)
            role = "viewer"
    rows = (await session.execute(select(Project).where(where).order_by(Project.created_at))).scalars().all()
    return [_project_out(p, role, user) for p in rows]


@router.post("/v1/projects", response_model=ProjectCreated, status_code=201, tags=["projects"])
async def new_project(
    body: ProjectCreate, user: User = Depends(current_user), session: AsyncSession = Depends(get_session)
) -> ProjectCreated:
    """Create a project in your personal workspace, or in a company where you are a member or higher.
    Its key is in the response once; copy it into the SDK."""
    org_id = body.organisation_id
    if org_id is not None:
        role = await role_in(session, user.user_id, org_id)
        if role is None:
            raise HTTPException(404, "No such company among yours")
        if not role_can(role, "project.create"):
            raise HTTPException(403, "Only an admin or owner can create a project in a company")
        scope = Project.organisation_id == org_id
    else:
        scope = (Project.owner_user_id == user.user_id) & Project.organisation_id.is_(None)
    owned = (await session.execute(select(func.count()).select_from(Project).where(scope))).scalar_one()
    if owned >= MAX_PROJECTS_PER_USER:
        raise HTTPException(409, f"You already have {MAX_PROJECTS_PER_USER} projects, which is the most "
                                 "one account can have. Delete one you no longer use first.")
    for _ in range(3):  # the slug has a random suffix; retry the rare collision
        try:
            project, key = await create_project(session, slug_for(body.name), name=body.name.strip(),
                                                owner_user_id=user.user_id, organisation_id=org_id,
                                                billing_mode=body.billing_mode or "per_use", plan="free",
                                                plan_fee_usd_month=body.plan_fee_usd_month)
            if org_id is not None:
                await audit_project(session, project, user, "project_created")
                await session.commit()
            return ProjectCreated(project=_project_out(project, role if org_id is not None else "owner", user), api_key=key)
        except ProjectExists:
            continue
    raise HTTPException(409, "Could not create a unique project id; try again")


@router.get("/v1/projects/{project_id}", response_model=ProjectOut, tags=["projects"])
async def get_project(project: Project = Depends(owned_project), user: User = Depends(current_user)) -> ProjectOut:
    return _project_out(project, user=user)


@router.patch("/v1/projects/{project_id}/plan", response_model=ProjectOut, tags=["projects"])
async def switch_plan(
    project_id: str, body: PlanSwitch, user: User = Depends(current_user), session: AsyncSession = Depends(get_session),
) -> ProjectOut:
    """Move a project between free and pro. Only for the server owner's accounts (ADMIN_EMAILS); nobody else, whatever their role.
    No payment is handled here. Written to the log, and to the company audit trail for a company project."""
    if not can_switch_plan(user):
        raise HTTPException(403, "Only the server owner can change a project's plan")
    project = await session.get(Project, project_id)
    if project is None:
        raise HTTPException(404, "No such project")
    before, project.plan = project.plan, body.plan
    if before != body.plan:
        project.plan_notice = body.plan  # the owner of the project sees this once, then dismisses it
        if body.plan == "pro":
            await session.execute(update(PlanRequest).where(PlanRequest.project_id == project.project_id, PlanRequest.status == "pending")
                                  .values(status="done", resolved_at=datetime.now(UTC)))
    log.info("plan switched", extra={"project_id": project.project_id, "user_id": str(user.user_id), "from": before, "to": body.plan})
    await audit_project(session, project, user, "plan_switched", plan=body.plan)
    await session.commit()
    return _project_out(project, user=user)


DEFAULT_PRO_INSTRUCTIONS = ("To get Pro, ask the person who runs this service. They will tell you how to pay, "
                            "and switch your project once they have received it. You will see a notice here when it is done.")


async def _open_request(session: AsyncSession, project_id: str) -> PlanRequest | None:
    return (await session.execute(select(PlanRequest).where(PlanRequest.project_id == project_id, PlanRequest.status == "pending"))).scalar_one_or_none()


def _request_out(req: PlanRequest | None) -> PlanRequestOut:
    return PlanRequestOut(status="pending" if req else "none", requested_at=req.requested_at if req else None,
                          instructions=get_settings().pro_payment_instructions or DEFAULT_PRO_INSTRUCTIONS)


async def _tell_the_owner(project: Project) -> None:
    """A one-line message to the owner's own webhook (OPERATOR_WEBHOOK_URL), if set. No email or other detail is sent. Never fails the request."""
    url = get_settings().operator_webhook_url
    if not url:
        return
    message = f"TokenHeron: the project '{project.name or project.project_id}' asked for Pro."
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            await client.post(url, json={"text": message, "content": message})
    except httpx.HTTPError as exc:
        log.warning("owner webhook for a Pro request failed: %s", type(exc).__name__)


@router.get("/v1/projects/{project_id}/plan-request", response_model=PlanRequestOut, tags=["projects"])
async def get_plan_request(project: Project = Depends(owned_project), session: AsyncSession = Depends(get_session)) -> PlanRequestOut:
    """Whether this project has asked for Pro, and how to pay. Nothing is paid in the app."""
    return _request_out(await _open_request(session, project.project_id))


@router.post("/v1/projects/{project_id}/plan-request", response_model=PlanRequestOut, tags=["projects"])
async def ask_for_pro(project: Project = Depends(owned_project), user: User = Depends(current_user), session: AsyncSession = Depends(get_session)) -> PlanRequestOut:
    """Ask for Pro. One open request per project (asking again changes nothing). The service owner is told through their own webhook when
    one is set, and switches the project after being paid outside the app."""
    if project.plan == "pro":
        raise HTTPException(409, "This project is already on Pro")
    created = (await session.execute(
        insert(PlanRequest).values(project_id=project.project_id, user_id=user.user_id)
        .on_conflict_do_nothing(index_elements=["project_id"], index_where=text("status = 'pending'")).returning(PlanRequest.request_id))).first()
    if created is not None:
        await audit_project(session, project, user, "pro_requested")
        log.info("pro requested", extra={"project_id": project.project_id, "user_id": str(user.user_id)})
    await session.commit()
    if created is not None:
        await _tell_the_owner(project)
    return _request_out(await _open_request(session, project.project_id))


@router.delete("/v1/projects/{project_id}/plan-request", status_code=204, tags=["projects"])
async def withdraw_plan_request(project: Project = Depends(owned_project), session: AsyncSession = Depends(get_session)) -> Response:
    """Take the request back."""
    await session.execute(update(PlanRequest).where(PlanRequest.project_id == project.project_id, PlanRequest.status == "pending")
                          .values(status="withdrawn", resolved_at=datetime.now(UTC)))
    await session.commit()
    return Response(status_code=204)


@router.delete("/v1/projects/{project_id}/plan-notice", status_code=204, tags=["projects"])
async def dismiss_plan_notice(project: Project = Depends(owned_project), session: AsyncSession = Depends(get_session)) -> Response:
    """The owner of the project has seen that the plan changed: stop showing the notice."""
    project.plan_notice = None
    await session.commit()
    return Response(status_code=204)


@router.get("/v1/admin/plan-requests", response_model=list[AdminPlanRequestOut], tags=["projects"])
async def list_plan_requests(user: User = Depends(current_user), session: AsyncSession = Depends(get_session)) -> list[AdminPlanRequestOut]:
    """Projects waiting to be switched to Pro, oldest first. Only for the server owner's accounts (ADMIN_EMAILS). Switch one with PATCH /v1/projects/{id}/plan."""
    if not can_switch_plan(user):
        raise HTTPException(403, "Only the server owner can see Pro requests")
    rows = (await session.execute(
        select(PlanRequest, Project, User.email).join(Project, Project.project_id == PlanRequest.project_id)
        .outerjoin(User, User.user_id == PlanRequest.user_id).where(PlanRequest.status == "pending").order_by(PlanRequest.requested_at))).all()
    return [AdminPlanRequestOut(project_id=p.project_id, project_name=p.name or p.project_id, requester_email=email, requested_at=r.requested_at) for r, p, email in rows]


@router.patch("/v1/projects/{project_id}", response_model=ProjectOut, tags=["projects"])
async def patch_project(
    body: ProjectPatch, project: Project = Depends(owned_project), session: AsyncSession = Depends(get_session),
    user: User = Depends(current_user),
) -> ProjectOut:
    """Change the name, the alert webhook (https only; null removes it), the monthly re-test cap, the
    project-wide re-test switch or how long run content is kept. Only the fields sent change. A shorter
    retention applies at the next daily clean-up."""
    sent = body.model_fields_set
    secret_once: str | None = None
    if "name" in sent and body.name:
        project.name = body.name.strip()
    if "webhook_url" in sent:
        if body.webhook_url is not None:
            try:
                await check_outbound(body.webhook_url, allow_private=get_settings().allow_private_urls)
            except UnsafeUrl as exc:
                raise HTTPException(422, f"webhook_url: {exc}") from exc
        current = _masked(project, get_url)
        changed = body.webhook_url != current
        set_url(project, body.webhook_url)  # encrypted; any plaintext copy is cleared
        existing = _masked(project, get_secret)
        if body.webhook_url is not None and (not existing or current is None):
            existing = secret_once = generate_webhook_secret()  # a first address gets a fresh secret, shown once
        set_secret(project, existing or generate_webhook_secret())
        if changed and body.webhook_url is not None:
            await retry_given_up_alerts(session, project.project_id)
    if body.new_webhook_secret and "new_webhook_secret" in sent:
        if not has_url(project):
            raise HTTPException(422, "new_webhook_secret: add a webhook address first, then ask for a new secret")
        secret_once = generate_webhook_secret()
        set_secret(project, secret_once)
    if "text_readable_by_key" in sent and body.text_readable_by_key is not None:
        was = bool(project.text_readable_by_key or project.key_text_grandfathered)
        project.text_readable_by_key = body.text_readable_by_key
        if not body.text_readable_by_key:
            project.key_text_grandfathered = False  # switching it off ends the grandfathering too
        if body.text_readable_by_key != was:
            await audit_project(session, project, user, "key_text_access_changed", enabled=body.text_readable_by_key)
    if "retest_monthly_cap_usd" in sent and body.retest_monthly_cap_usd is not None:
        project.retest_monthly_cap_usd = Decimal(str(body.retest_monthly_cap_usd))
    if "monthly_budget_usd" in sent:  # null clears it
        project.monthly_budget_usd = (
            None if body.monthly_budget_usd is None else Decimal(str(body.monthly_budget_usd)))
    if "retest_allowed" in sent and body.retest_allowed is not None:
        project.retest_allowed = body.retest_allowed
    if "content_retention_days" in sent and body.content_retention_days is not None:
        project.content_retention_days = body.content_retention_days
    if "store_tool_arguments" in sent and body.store_tool_arguments is not None:
        project.store_tool_arguments = body.store_tool_arguments
    if "plan_fee_usd_month" in sent:  # null clears it
        project.plan_fee_usd_month = None if body.plan_fee_usd_month is None else Decimal(str(body.plan_fee_usd_month))
    if "billing_mode" in sent and body.billing_mode is not None:
        project.billing_mode = body.billing_mode
    if "budget_timezone" in sent and body.budget_timezone is not None:
        if not is_timezone(body.budget_timezone):
            raise HTTPException(422, "budget_timezone: not a known timezone name (for example Europe/Berlin or UTC)")
        project.budget_timezone = body.budget_timezone
    if "budget_alert_levels" in sent and body.budget_alert_levels is not None:
        project.budget_alert_levels = body.budget_alert_levels
    if "budget_alert_projected" in sent and body.budget_alert_projected is not None:
        project.budget_alert_projected = body.budget_alert_projected
    if "budget_alert_webhook" in sent and body.budget_alert_webhook is not None:
        if body.budget_alert_webhook and not has_url(project):
            raise HTTPException(422, "budget_alert_webhook: add a webhook address first, then turn this on")
        project.budget_alert_webhook = body.budget_alert_webhook
    if "notice_alert_webhook" in sent and body.notice_alert_webhook is not None:
        if body.notice_alert_webhook and not has_url(project):
            raise HTTPException(422, "notice_alert_webhook: add a webhook address first, then turn this on")
        project.notice_alert_webhook = body.notice_alert_webhook
    if "auto_retests" in sent and body.auto_retests is not None:  # opt in: paid replays that start without a per-replay confirmation
        if body.auto_retests and not get_settings().auto_replays:
            raise HTTPException(422, "Automatic trials are switched off on this server. Every trial starts only after you review and confirm it.")
        project.auto_retests = body.auto_retests
    if "ai_summary_consent" in sent and body.ai_summary_consent is not None:
        if body.ai_summary_consent and summary_host() is None:
            raise HTTPException(422, "ai_summary_consent: this server has no summary service, so there is nothing to turn on")
        project.ai_summary_consent = body.ai_summary_consent
    # The audit line names the settings that were sent, never their values (a webhook address can hold a secret).
    await audit_project(session, project, user, "project_settings_changed", fields=sorted(sent))
    await session.commit()
    return _project_out(project, await role_in(session, user.user_id, project.organisation_id) or "owner"
                        if project.organisation_id else "owner", secret_once=secret_once)


@router.delete("/v1/projects/{project_id}/tool-inputs", response_model=ToolInputsDeleted, tags=["projects"])
async def delete_tool_inputs(
    project: Project = Depends(owned_project), session: AsyncSession = Depends(get_session)
) -> ToolInputsDeleted:
    """Remove the stored inputs of tool calls from every run of this project. Tool names, ids, counts, costs
    and everything else stay. It does not change the switch: new inputs are kept again if it is on."""
    rows = (await session.execute(
        select(Run).where(Run.project_id == project.project_id, Run.tool_calls.is_not(None),
                          cast(Run.tool_calls, Text).like('%"arguments"%')))).scalars().all()
    for run in rows:
        run.tool_calls = [{k: v for k, v in c.items() if k != "arguments"} if isinstance(c, dict) else c
                          for c in run.tool_calls]
    await session.commit()
    return ToolInputsDeleted(runs_cleared=len(rows))


@router.post("/v1/projects/{project_id}/runs/{run_id}/clear-text", status_code=204, tags=["projects"])
async def clear_run_text(
    run_id: uuid.UUID, project: Project = Depends(owned_project), user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> Response:
    """Remove the stored text of ONE call (question, answer, tool inputs, the right answer, the search copy) now, without waiting for the
    retention period. The figures stay: tokens, cost, time, pass or fail and its reason. Only an owner (or a company admin) may do this.
    The summaries written from stored text for this call's AI task are removed with it; they are written again from what remains."""
    run = (await session.execute(select(Run).where(Run.run_id.in_([run_id, stored_run_id(project.project_id, run_id)]),
                                                   Run.project_id == project.project_id))).scalar_one_or_none()
    if run is None:
        raise HTTPException(404, "No such call in this project")
    if run.content_removed_at is None:
        run.prompt = run.output = run.tool_calls = run.expected = run.embedding = None
        run.content_removed_at = datetime.now(UTC)
        if run.job_id is not None:
            await session.execute(delete(TaskSummary).where(TaskSummary.job_id == run.job_id))
            await session.execute(delete(RecommendationSummary).where(RecommendationSummary.job_id == run.job_id))
        await audit_project(session, project, user, "run_text_cleared")
    await session.commit()
    return Response(status_code=204)


@router.delete("/v1/projects/{project_id}/jobs/{job_name}", response_model=JobDeleted, tags=["projects"])
async def delete_ai_task(
    job_name: str, confirm: str = Query(description="The AI task's name again, as typed by the person"),
    project: Project = Depends(owned_project), user: User = Depends(current_user), session: AsyncSession = Depends(get_session),
) -> JobDeleted:
    """Delete one AI task and every call recorded under it, for good. Only an owner (or a company admin). The totals shrink by what the task
    used. Groups that were being sorted into it become unnamed again. A call that names this task in code is refused until it is added again."""
    job = (await session.execute(select(Job).where(Job.project_id == project.project_id, Job.name == job_name))).scalar_one_or_none()
    if job is None:
        raise HTTPException(404, "No such AI task in this project")
    if confirm != job.name:
        raise HTTPException(422, "confirm must equal the AI task's name")
    calls, released = await delete_job(session, job)
    await audit_project(session, project, user, "task_deleted", calls=calls)
    await session.commit()
    return JobDeleted(calls_deleted=calls, groups_released=released)


@router.delete("/v1/projects/{project_id}", status_code=204, tags=["projects"])
async def delete_project_endpoint(
    confirm: str = Query(description="The project id again, so a project is never deleted by accident"),
    project: Project = Depends(owned_project), session: AsyncSession = Depends(get_session),
    user: User = Depends(current_user),
) -> Response:
    """Delete the project and everything recorded under it: jobs, runs with their prompts and answers,
    re-tests, recommendations, alerts, the stored provider key and usage limits. It cannot be undone,
    and the project key stops working at once."""
    if confirm != project.project_id:
        raise HTTPException(422, "confirm must equal the project id")
    project_id = project.project_id
    await audit_project(session, project, user, "project_deleted")
    await delete_project(session, project_id)
    await session.commit()
    log.info("project deleted by its owner", extra={"project_id": project_id})
    return Response(status_code=204)


@router.post("/v1/projects/{project_id}/key", response_model=ProjectKey, tags=["projects"])
async def new_project_key(
    project: Project = Depends(owned_project), session: AsyncSession = Depends(get_session),
    user: User = Depends(current_user),
) -> ProjectKey:
    key = rotate_key(project)
    await audit_project(session, project, user, "project_key_replaced")
    await session.commit()
    log.info("project key rotated", extra={"project_id": project.project_id})
    return ProjectKey(api_key=key)


@router.delete("/v1/me", status_code=204, tags=["auth"])
async def delete_my_account(
    request: Request,
    confirm: str = Query(description="Your email address again, so an account is never deleted by accident"),
    user: User = Depends(current_user), session: AsyncSession = Depends(get_session),
) -> Response:
    """Delete your account and your personal projects with everything recorded under them. Companies you were in keep
    their projects and lose only you. Refused while you are the only owner of a company: hand it over or delete it first."""
    if confirm.strip().lower() != user.email.strip().lower():
        raise HTTPException(422, "confirm must equal your email address")
    blocking = await delete_account(session, user)
    if blocking:
        await session.rollback()
        raise HTTPException(409, "You are the only owner of: " + ", ".join(blocking)
                            + ". Make someone else an owner, or delete the company, first.")
    await session.commit()
    request.session.clear()
    return Response(status_code=204)
