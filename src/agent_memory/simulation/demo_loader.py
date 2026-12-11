"""Writes the made-up company "Northwind Labs" (simulation/demo_company.py) into a database, in one go, in a few minutes.

It runs the product's own service code in this process (the company layout writer `auth/tree.py`, `costing.compute_cost`, the price
lookup `pricing.resolve_price`, the outcome checker). It does NOT go through the web path, so no web rate limit is touched, weakened or
bypassed. A test (tests/test_demo_loader_contract.py) sends the same events through the real ingest code and through this loader and
compares what is stored, so the shortcut stays honest.

How the made-up usage is stored (and why)
- Every person has ONE private "seat" project (projects.kind = 'seat'): owned by that person, counted toward their smallest group
  (contributes_to_team_id), billed under their account. All of their usage sits there, so group, account, model and person-unit figures
  can all be worked out the way the real portal works them out. The generator's ten named projects are kept as the run's `feature` label
  and as the task (job) the run belongs to; they are not separate company projects, because a run can sit in one project only.
- The generator makes one record per person, day, project, model and kind of call, with a `calls` count (about nine million calls in all).
  Writing one row per call would be far too many rows, so ONE ROW STANDS FOR ONE DAY'S CALLS OF ONE KIND: its tokens and cost are the whole
  day's, and the number of calls it stands for is kept in usage_raw as `calls_in_row`. A row count is therefore a count of records, not of calls.
- No prompt and no answer exists anywhere (prompt and output are empty and the row says the text was removed). Nothing is queued for
  indexing and no live-flow history is written.
- The person who left has no project: their totals went into the anonymous weekly archive (team_usage_archive), as the product does.

Safety
- It refuses to start if any model the made-up usage names is missing from the model list (`model_catalog`) or has no price. It never adds a
  model, a price or any row to a table shared by all companies.
- It only ever deletes and writes rows that belong to the sample company (its organisation id, its made-up people, their projects).
- It refuses to touch an organisation that is not flagged made-up.
- A second, independent copy for one person's own account is built with `build_demo_company(salt=...)` and loaded under its own
  organisation id. The reset is keyed on that organisation id alone (its login keys `demo:<org>:...`, its projects), so a copy never
  clears or shares rows with the shared sample or with another copy. `attach_owner` then lets a real, existing user see it.
"""

from __future__ import annotations

import secrets
import uuid
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import delete, func, insert, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import tree
from ..auth.orgs import hash_token
from ..checks import check_run
from ..costing import compute_cost
from ..models import (
    CatalogEntry,
    Job,
    Membership,
    OrgAccount,
    OrgAccountNode,
    OrgEvent,
    OrgInvite,
    OrgNodeRole,
    OrgNoticeAck,
    Organisation,
    PlanCatalog,
    Project,
    Run,
    Team,
    TeamExtraUsage,
    TeamLimit,
    TeamUsageArchive,
    User,
)
from ..pricing import PRICED, resolve_price
from ..security import hash_key
from .demo_company import EMAIL_DOMAIN, DemoCompany, seat_project_id

# The sample company's own, fixed id: the same on every machine, so a link or a setting that names it keeps working after a reset.
DEMO_ORG_ID = uuid.uuid5(uuid.NAMESPACE_URL, "https://tokenheron.example/sample-company/northwind-labs")
PERSONAS = ("admin", "manager", "employee")
GROUP_LABELS = {"department": "Department", "team": "Team", "group": "Squad"}
BATCH = 2000


class DemoLoadRefused(RuntimeError):
    """The loader will not run, and says why in plain words."""


class MissingModels(DemoLoadRefused):
    def __init__(self, names: list[str]):
        self.names = names
        super().__init__(
            "These AI models are not in the model list yet: " + ", ".join(names) + ". The sample company never adds models or prices "
            "to the shared model list. Add them to the model list first (the usual price sync does this), then run this again.")


def user_id_for(org_id: uuid.UUID, person_id: str) -> uuid.UUID:
    return uuid.uuid5(org_id, f"user:{person_id}")


def persona_user_id(org_id: uuid.UUID | str, persona: str) -> uuid.UUID:
    """The made-up person a visitor becomes. Fixed, so the server can name them without looking anything up."""
    return uuid.uuid5(uuid.UUID(str(org_id)), f"persona:{persona}")


def _google_sub(org_id: uuid.UUID, person_id: str) -> str:
    return f"demo:{org_id}:{person_id}"


@dataclass
class LoadReport:
    org_id: uuid.UUID
    people: int
    groups: int
    runs: int
    first_day: str
    last_day: str
    seconds: float = 0.0


# ---------------------------------------------------------------------------------------------------------------------
# Checks before anything is written

async def models_missing(session: AsyncSession, names: set[str]) -> list[str]:
    """Names that are not in the model list, or are there without a price in force. Read-only."""
    missing = []
    for name in sorted(names):
        listed = (await session.execute(select(func.count()).select_from(CatalogEntry).where(CatalogEntry.model == name))).scalar_one()
        if not listed or (await resolve_price(session, name, name)).status != PRICED:
            missing.append(name)
    return missing


async def check_models(session: AsyncSession, dc: DemoCompany) -> None:
    missing = await models_missing(session, {e["model"] for e in dc.events})
    if missing:
        raise MissingModels(missing)


# ---------------------------------------------------------------------------------------------------------------------
# Reset: only the sample company's own rows

_DEMO_USERS = "SELECT user_id FROM users WHERE google_sub LIKE :sub AND email LIKE '%@" + EMAIL_DOMAIN + "'"


async def _demo_project_ids(session: AsyncSession, org_id: uuid.UUID) -> list[str]:
    users = (await session.execute(text(_DEMO_USERS), {"sub": f"demo:{org_id}:%"})).scalars().all()
    rows = await session.execute(select(Project.project_id).where(
        (Project.organisation_id == org_id) | (Project.owner_user_id.in_(users) if users else text("false"))))
    return list(rows.scalars())


async def _children_of(session: AsyncSession, table: str) -> list[tuple[str, str]]:
    """(table, column) pairs whose foreign key points at `table`."""
    rows = await session.execute(text(
        "SELECT cl.relname, a.attname FROM pg_constraint c JOIN pg_class cl ON cl.oid = c.conrelid "
        "JOIN pg_class rf ON rf.oid = c.confrelid JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = ANY(c.conkey) "
        "JOIN pg_namespace n ON n.oid = cl.relnamespace WHERE c.contype = 'f' AND rf.relname = :t AND n.nspname = current_schema()"),
        {"t": table})
    return [(r[0], r[1]) for r in rows]


# Tables shared by every company. The reset must never delete from one of these.
SHARED_TABLES = frozenset({"model_catalog", "model_prices", "price_versions", "official_prices", "price_sources", "notice_sources",
                           "model_notices", "news_items", "scheduler_heartbeats", "email_suppressions", "plan_catalog_global"})


async def _delete_project_rows(session: AsyncSession, project_ids: list[str]) -> None:
    """Everything that hangs off the sample company's projects, found from the database's own foreign keys, children first."""
    if not project_ids:
        return
    done: set[str] = set()

    async def purge(table: str, where_sql: str, params: dict[str, Any]) -> None:
        if table in SHARED_TABLES:
            raise DemoLoadRefused(f"Refusing to delete from the shared table {table}")
        for child, col in await _children_of(session, table):
            if child == table or child in SHARED_TABLES:
                continue
            pk = await _pk_of(session, table)
            await purge(child, f'"{col}" IN (SELECT "{pk}" FROM "{table}" WHERE {where_sql})', params)
        await session.execute(text(f'DELETE FROM "{table}" WHERE {where_sql}'), params)
        done.add(table)

    for table in ("runs", "jobs", "call_groups", "retests"):
        await purge(table, "project_id = ANY(:pids)", {"pids": project_ids})
    # tables with a project_id column that no table below them points at (limits, alerts, flow events, health, ...)
    cols = (await session.execute(text(
        "SELECT table_name FROM information_schema.columns WHERE column_name = 'project_id' AND table_schema = current_schema()"))).scalars().all()
    for table in cols:
        if table in done or table == "projects" or table in SHARED_TABLES:
            continue
        await session.execute(text(f'DELETE FROM "{table}" WHERE project_id = ANY(:pids)'), {"pids": project_ids})
    await session.execute(delete(Project).where(Project.project_id.in_(project_ids)))


async def _pk_of(session: AsyncSession, table: str) -> str:
    row = (await session.execute(text(
        "SELECT a.attname FROM pg_index i JOIN pg_attribute a ON a.attrelid = i.indrelid AND a.attnum = ANY(i.indkey) "
        "WHERE i.indrelid = CAST(quote_ident(:t) AS regclass) AND i.indisprimary ORDER BY array_position(i.indkey, a.attnum) LIMIT 1"),
        {"t": table})).scalar_one_or_none()
    if row is None:
        raise DemoLoadRefused(f"Refusing to reset: the table {table} has no single key to follow")
    return row


async def reset_demo_org(session: AsyncSession, org_id: uuid.UUID) -> bool:
    """Remove the sample company and its made-up people. Returns False when there was nothing to remove. Refuses an organisation that is
    not flagged made-up (the flag is the only thing that makes a company safe to wipe)."""
    org = await session.get(Organisation, org_id)
    users = (await session.execute(text(_DEMO_USERS), {"sub": f"demo:{org_id}:%"})).scalars().all()
    if org is None and not users:
        return False
    if org is not None and not org.is_synthetic:
        raise DemoLoadRefused("That company is not marked as made-up, so it will not be reset. Nothing was changed.")
    pids = await _demo_project_ids(session, org_id)
    await _delete_project_rows(session, pids)
    team_ids = select(Team.team_id).where(Team.org_id == org_id)
    account_ids = select(OrgAccount.account_id).where(OrgAccount.org_id == org_id)
    seat_ids = select(OrgAccountNode.seat_group_id).where(OrgAccountNode.account_id.in_(account_ids))
    for stmt in (
        delete(TeamLimit).where(TeamLimit.team_id.in_(team_ids)),
        delete(TeamUsageArchive).where(TeamUsageArchive.team_id.in_(team_ids)),
        delete(TeamExtraUsage).where(TeamExtraUsage.team_id.in_(team_ids)),
        delete(OrgNodeRole).where(OrgNodeRole.org_id == org_id),
        delete(OrgAccountNode).where(OrgAccountNode.seat_group_id.in_(seat_ids)),
    ):
        await session.execute(stmt)
    for table in ("advisor_settings", "advisor_scenarios", "plan_advice_snapshots", "org_events", "org_invites", "org_notice_acks",
                  "org_node_closure", "join_codes", "org_privacy_changes"):  # the last two: made by a real owner of a copy
        await session.execute(text(f"DELETE FROM {table} WHERE org_id = :o"), {"o": org_id})
    await session.execute(delete(OrgAccount).where(OrgAccount.org_id == org_id))
    await session.execute(delete(PlanCatalog).where(PlanCatalog.org_id == org_id))
    await session.execute(delete(Membership).where(Membership.org_id == org_id))
    await session.execute(update_null_team_parents(org_id))
    await session.execute(delete(Team).where(Team.org_id == org_id))
    if org is not None:
        await session.execute(delete(Organisation).where(Organisation.org_id == org_id))
    if users:
        await session.execute(delete(User).where(User.user_id.in_(users)))
    try:
        await session.flush()
    except IntegrityError as exc:
        raise DemoLoadRefused(
            "The sample company has rows from a newer feature that this reset does not know about yet, so it could not be removed. "
            "Nothing was changed.") from exc
    return True


def update_null_team_parents(org_id: uuid.UUID):
    from sqlalchemy import update
    return update(Team).where(Team.org_id == org_id).values(parent_id=None)


async def attach_owner(session: AsyncSession, org_id: uuid.UUID, user_id: uuid.UUID, role: str = "admin", *, commit: bool = True) -> Membership:
    """Make a REAL, already existing person an active member of a loaded sample company (so one account can look at its own copy).
    Never creates a user. Safe to run again: an active membership just gets the role, an ended one is brought back. Refuses a person
    who does not exist, a company that does not exist, or one that is not flagged made-up. Note that loading the company again clears
    its memberships, so run this after every load."""
    if role not in ("admin", "member", "viewer"):
        raise DemoLoadRefused(f"The role must be admin, member or viewer, not {role!r}.")
    org = await session.get(Organisation, org_id)
    if org is None or not org.is_synthetic:
        raise DemoLoadRefused("That company does not exist or is not marked as made-up, so nobody was attached to it.")
    user = await session.get(User, user_id)
    if user is None:
        raise DemoLoadRefused("That person does not exist. This never creates people, so nobody was attached.")
    now = datetime.now(UTC)
    member = await session.get(Membership, (org_id, user_id))
    if member is None:
        member = Membership(org_id=org_id, user_id=user_id, role=role, status="active", joined_at=now, created_at=now, share_usage=False)
        session.add(member)
    else:
        member.role, member.status, member.ended_reason, member.ended_at = role, "active", None, None
    await session.flush()
    if commit:
        await session.commit()
    return member


# ---------------------------------------------------------------------------------------------------------------------
# The load

def _midday(day: str, n: int) -> datetime:
    d = date.fromisoformat(day)
    return datetime(d.year, d.month, d.day, 8, 0, tzinfo=UTC) + timedelta(seconds=(n * 37) % (9 * 3600))


def _monday(d: date) -> date:
    return d - timedelta(days=d.weekday())


async def _batches(session: AsyncSession, table, rows: list[dict], say: Callable[[str], None], label: str) -> None:
    for i in range(0, len(rows), BATCH):
        await session.execute(insert(table), rows[i:i + BATCH])
        done = min(i + BATCH, len(rows))
        if len(rows) > BATCH and (done == len(rows) or (i // BATCH) % 4 == 3):
            say(f"  {label}: {done:,} of {len(rows):,}")


async def load_demo_company(session: AsyncSession, dc: DemoCompany, *, org_id: uuid.UUID = DEMO_ORG_ID,
                            say: Callable[[str], None] = lambda _msg: None, commit: bool = True,
                            now: datetime | None = None) -> LoadReport:
    """Reset the company under `org_id` (and only that one), then write it again from `dc`, all in one transaction. Idempotent: running it
    twice gives the same company."""
    import time

    started = time.monotonic()
    now = now or datetime.now(UTC)
    say("Checking that every AI model the sample company uses is in the model list...")
    await check_models(session, dc)
    say("Clearing out the old sample company (only the sample company, nothing else)...")
    removed = await reset_demo_org(session, org_id)
    say("  An older sample company was removed." if removed else "  There was no older sample company.")

    # ---- the company, its people and its layout -------------------------------------------------------------------
    say("Creating the company and its layout...")
    session.add(Organisation(org_id=org_id, name=dc.company["name"], is_synthetic=True))
    await session.flush()
    persona_of_person = {v["person_id"]: k for k, v in dc.personas.items()}
    people = dc.people + dc.former_people
    uid: dict[str, uuid.UUID] = {}
    for p in people:
        persona = persona_of_person.get(p["id"])
        uid[p["id"]] = persona_user_id(org_id, persona) if persona else user_id_for(org_id, p["id"])
    users = [{"user_id": uid[p["id"]], "google_sub": _google_sub(org_id, p["id"]), "email": p["email"], "name": p["name"],
              "ui_flags": {}, "session_epoch": 0} for p in people]
    await _batches(session, User, users, say, "people")

    admin_user = uid[dc.personas["admin"]["person_id"]]
    team_of: dict[str, uuid.UUID] = {}
    for n in sorted((n for n in dc.nodes if n["parent_id"] is not None), key=lambda n: n["level"]):
        parent = None if n["parent_id"] == "company" else team_of[n["parent_id"]]
        team = await tree.create_group(session, org_id, admin_user, n["name"], kind=GROUP_LABELS.get(n["kind"], "Team"),
                                       parent_id=parent, commit=False)
        team_of[n["id"]] = team.team_id
    say(f"  {len(team_of)} groups in the layout.")

    # ---- memberships -----------------------------------------------------------------------------------------------
    first = datetime.combine(dc.first_day, datetime.min.time(), tzinfo=UTC)
    members = []
    for p in dc.people:
        persona = persona_of_person.get(p["id"])
        members.append({"org_id": org_id, "user_id": uid[p["id"]], "role": "admin" if persona == "admin" else "member",
                        "status": "active", "joined_at": first, "created_at": first, "team_id": team_of[p["group_id"]],
                        "share_usage": True, "connected_at": first, "counted_via_join_at": first})
    for p in dc.former_people:
        left = datetime.combine(date.fromisoformat(p["left_on"]), datetime.min.time(), tzinfo=UTC)
        members.append({"org_id": org_id, "user_id": uid[p["id"]], "role": "member", "status": "ended", "ended_reason": "left",
                        "joined_at": first, "created_at": first, "ended_at": left, "team_id": None, "share_usage": False})
    await _batches(session, Membership, members, say, "memberships")
    manager = dc.personas["manager"]
    session.add(OrgNodeRole(org_id=org_id, user_id=uid[manager["person_id"]], node_id=team_of[manager["scope_id"]], role="manager",
                            created_by=admin_user))
    from ..auth.privacy import NOTICE_VERSION
    await _batches(session, OrgNoticeAck, [{"org_id": org_id, "user_id": uid[p["id"]], "version": NOTICE_VERSION}
                                           for p in dc.people], say, "notice")

    # ---- accounts, plans, seat groups, limits, extra usage ---------------------------------------------------------
    say("Adding the AI accounts, plans and seat groups...")
    dept_of_account = {}
    for p in dc.people:
        dept_of_account.setdefault(p["account_id"], p["department_id"])
    account_row: dict[str, OrgAccount] = {}
    plan_row: dict[str, PlanCatalog] = {}
    for a in dc.accounts:
        plan = None
        if a["kind"] == "seat_group":
            week = a["weekly_allowance_per_seat_usd_example"]
            plan = PlanCatalog(org_id=org_id, plan_key=f"sample-{a['id']}", provider="anthropic", name=a["plan_name"],
                               seat_kind="team_standard" if "Team" in a["plan_name"] else "individual",
                               fee_usd_month=Decimal(str(a["fee_per_seat_month_usd"])), fee_note=a["fee_source"],
                               allowance_usd_week=Decimal(str(week)), allowance_usd_month=Decimal(str(round(week * 52 / 12, 2))),
                               allowance_source="typed", source_label="Example allowance typed for the sample company",
                               as_of=dc.today, label="example")
            session.add(plan)
            plan_row[a["id"]] = plan
        home = dept_of_account.get(a["id"]) if a["kind"] == "seat_group" else None
        acc = OrgAccount(org_id=org_id, name=a["name"], provider="anthropic", kind="seat_group" if a["kind"] == "seat_group" else "api_key",
                         seats=a["seats"] or None, home_node_id=team_of[home] if home else None, billing_cadence="monthly")
        session.add(acc)
        account_row[a["id"]] = acc
    await session.flush()
    for a in dc.accounts:
        if a["id"] in plan_row:
            account_row[a["id"]].plan_id = plan_row[a["id"]].catalog_id
    seats: dict[tuple[str, str], int] = defaultdict(int)
    for p in dc.people:
        if p["account_id"] in plan_row:
            seats[(p["account_id"], p["group_id"])] += 1
    for (acc_id, group_id), n in sorted(seats.items()):
        session.add(OrgAccountNode(account_id=account_row[acc_id].account_id, node_id=team_of[group_id], seats=n,
                                   effective_from=dc.first_day))
    resets = datetime.combine(_monday(dc.today) + timedelta(days=7), datetime.min.time(), tzinfo=UTC)
    for lim in dc.team_limits:
        session.add(TeamLimit(team_id=team_of[lim["team_id"]], window_hours=168, resets_at=resets, measure=lim["measure"].upper(),
                              size=Decimal(str(lim["size_usd"]))))
    extra: dict[tuple[uuid.UUID, date], float] = defaultdict(float)
    for x in dc.extra_usage:
        week = date.fromisoformat(x["week_start"])
        extra[(team_of[dept_of_account[x["account_id"]]], week.replace(day=1))] += x["usd"]
    for (team_id, month), usd in sorted(extra.items()):
        session.add(TeamExtraUsage(team_id=team_id, month=month, extra_usage_usd=Decimal(str(round(usd, 2)))))

    # ---- projects (one seat project per person) and tasks -----------------------------------------------------------
    say("Creating each person's private seat project...")
    acct_by_id = {a["id"]: a for a in dc.accounts}
    projects, project_of = [], {}
    for p in dc.people:
        a = acct_by_id[p["account_id"]]
        pid = seat_project_id(dc, p["id"])
        project_of[p["id"]] = pid
        subscription = a["kind"] == "seat_group"
        projects.append({
            "project_id": pid, "slug": pid, "name": "Seat project", "api_key_hash": hash_key(secrets.token_urlsafe(32)),
            "billing_mode": "subscription" if subscription else "per_use", "plan": "pro",
            "plan_fee_usd_month": Decimal(str(a["fee_per_seat_month_usd"])) if subscription else None,
            "owner_user_id": uid[p["id"]], "organisation_id": None, "team_id": None,
            "contributes_to_team_id": team_of[p["group_id"]], "kind": "seat", "account_id": account_row[p["account_id"]].account_id,
            "created_at": first, "content_retention_days": 30, "retest_allowed": False,
        })
    await _batches(session, Project, projects, say, "projects")
    name_of_project = {p["id"]: p["name"] for p in dc.projects}
    wanted = sorted({(project_of[e["person_id"]], e["project_id"]) for e in dc.events if e["person_id"] in project_of})
    jobs = [{"job_id": uuid.uuid5(org_id, f"job:{pr}:{pn}"), "project_id": pr, "name": name_of_project[pn],
             "description": "A made-up AI task in the sample company", "check_kind": "LATE_LABEL", "check_config": {}, "check_version": 1,
             "retest_consent": False} for pr, pn in wanted]
    await _batches(session, Job, jobs, say, "AI tasks")
    job_of = {(j["project_id"], pn): j["job_id"] for j, (_, pn) in zip(jobs, wanted, strict=True)}

    # ---- usage -----------------------------------------------------------------------------------------------------
    say(f"Writing {len(dc.events):,} usage records ({dc.first_day} to {dc.last_day})...")
    prices = {}
    for model in {e["model"] for e in dc.events}:
        resolution = await resolve_price(session, model, model)
        prices[model] = (resolution.price, resolution.version_id)
    judged = check_run("LATE_LABEL", {}, None, None)
    runs, archive = [], defaultdict(lambda: [0, 0, Decimal(0)])
    team_of_person = {p["id"]: team_of[p["group_id"]] for p in people}
    for i, e in enumerate(dc.events):
        price, version_id = prices[e["model"]]
        cost = compute_cost(price, e["tokens_in"], e["tokens_out"], e["cache_read_tokens"], e["cache_write_tokens"], 0, Decimal(1))
        if e["person_id"] not in project_of:  # the person who left: an anonymous weekly total on their old group
            slot = archive[(team_of_person[e["person_id"]], _monday(date.fromisoformat(e["day"])))]
            slot[0] += 1
            slot[1] += e["tokens_in"] + e["tokens_out"] + e["cache_read_tokens"] + e["cache_write_tokens"]
            slot[2] += cost
            continue
        at = _midday(e["day"], i)
        pr = project_of[e["person_id"]]
        runs.append({
            "run_id": uuid.uuid5(org_id, f"run:{dc.seed}:{i}"), "job_id": job_of[(pr, e["project_id"])], "project_id": pr,
            "prompt": None, "prompt_hash": hash_key(f"sample:{dc.seed}:{i}"), "model": e["model"], "model_version": e["model"],
            "tokens_in": e["tokens_in"], "tokens_out": e["tokens_out"], "cache_read_tokens": e["cache_read_tokens"],
            "cache_write_tokens": e["cache_write_tokens"], "cost_usd": cost, "output": None,
            "tool_call_count": e["tool_calls"] or None, "outcome": judged.outcome.value, "outcome_reason": judged.reason,
            "run_kind": "PRODUCTION", "state": "CAPTURED", "created_at": at, "content_removed_at": at,
            "feature": name_of_project[e["project_id"]], "usage_raw": {"calls_in_row": e["calls"]},
            "price_version_id": version_id, "price_status": PRICED,
        })
    await _batches(session, Run, runs, say, "usage records")
    for (team_id, week), (n, tokens, usd) in sorted(archive.items()):
        session.add(TeamUsageArchive(team_id=team_id, week_start=week, requests=n, tokens=tokens, cost_usd=usd))

    # ---- invites and the audit trail ---------------------------------------------------------------------------------
    for inv in dc.invites:
        withdrawn = inv["status"] == "withdrawn"
        session.add(OrgInvite(org_id=org_id, email=inv["email"], role="member", token_hash=hash_token(secrets.token_urlsafe(32)),
                              created_by=admin_user, created_at=now - timedelta(days=2), expires_at=now + timedelta(days=5),
                              revoked_at=now - timedelta(days=1) if withdrawn else None, team_id=team_of[inv["department_id"]]))
    session.add(OrgEvent(org_id=org_id, actor_user_id=admin_user, action="sample_company_loaded", detail={"seed": dc.seed}))
    await session.flush()
    if commit:
        await session.commit()
    seconds = time.monotonic() - started
    say(f"Done in {seconds:,.0f} seconds. {len(dc.people)} people, {len(team_of)} groups, {len(runs):,} usage records.")
    return LoadReport(org_id=org_id, people=len(dc.people), groups=len(team_of), runs=len(runs), first_day=dc.first_day.isoformat(),
                      last_day=dc.last_day.isoformat(), seconds=seconds)
