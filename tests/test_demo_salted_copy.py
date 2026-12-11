"""A second, fully independent copy of the sample company (salted ids) can live in the same database as the shared sample, for one
real person's own account. The shared sample never changes, and the copy can be reloaded as often as wanted."""

import uuid
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from sqlalchemy import func, insert, select, text

from agent_memory.auth import portal_demo
from agent_memory.insights import portal_story, portal_trends
from agent_memory.models import Membership, Organisation, User
from agent_memory.simulation.demo_company import build_demo_company, salt_token, salted, seat_project_id
from agent_memory.simulation.demo_loader import (
    DEMO_ORG_ID,
    DemoLoadRefused,
    attach_owner,
    load_demo_company,
    reset_demo_org,
)
from tests.demo_support import SampleClient, company, live  # noqa: F401

COPY_ORG = uuid.uuid5(uuid.NAMESPACE_URL, "https://tokenheron.example/tests/salted-copy")
SALT = "alice"
OWNER = "copy.owner@example.com"  # a REAL-looking address: never ends in example.invalid

# (label, SQL with :o = the organisation id, :s = the login-key pattern of that organisation's made-up people)
COUNTS = {
    "users": "SELECT count(*) FROM users WHERE google_sub LIKE :s",
    "memberships": "SELECT count(*) FROM memberships WHERE org_id = :o",
    "teams": "SELECT count(*) FROM teams WHERE org_id = :o",
    "closure": "SELECT count(*) FROM org_node_closure WHERE org_id = :o",
    "accounts": "SELECT count(*) FROM org_accounts WHERE org_id = :o",
    "plans": "SELECT count(*) FROM plan_catalog WHERE org_id = :o",
    "invites": "SELECT count(*) FROM org_invites WHERE org_id = :o",
    "roles": "SELECT count(*) FROM org_node_roles WHERE org_id = :o",
    "notice_acks": "SELECT count(*) FROM org_notice_acks WHERE org_id = :o",
    "limits": "SELECT count(*) FROM team_limits WHERE team_id IN (SELECT team_id FROM teams WHERE org_id = :o)",
    "extra_usage": "SELECT count(*) FROM team_extra_usage WHERE team_id IN (SELECT team_id FROM teams WHERE org_id = :o)",
    "archive": "SELECT count(*) FROM team_usage_archive WHERE team_id IN (SELECT team_id FROM teams WHERE org_id = :o)",
    "projects": "SELECT count(*) FROM projects WHERE owner_user_id IN (SELECT user_id FROM users WHERE google_sub LIKE :s)",
    "jobs": "SELECT count(*) FROM jobs WHERE project_id IN (SELECT project_id FROM projects WHERE owner_user_id IN "
            "(SELECT user_id FROM users WHERE google_sub LIKE :s))",
    "runs": "SELECT count(*) FROM runs WHERE project_id IN (SELECT project_id FROM projects WHERE owner_user_id IN "
            "(SELECT user_id FROM users WHERE google_sub LIKE :s))",
    "cost": "SELECT coalesce(sum(cost_usd), 0) FROM runs WHERE project_id IN (SELECT project_id FROM projects WHERE owner_user_id IN "
            "(SELECT user_id FROM users WHERE google_sub LIKE :s))",
}


async def counts(session, org_id) -> dict:
    p = {"o": org_id, "s": f"demo:{org_id}:%"}
    return {k: (await session.execute(text(sql), p)).scalar_one() for k, sql in COUNTS.items()}


async def ids_of(session, org_id) -> dict[str, set]:
    p = {"o": org_id, "s": f"demo:{org_id}:%"}
    q = {
        "users": "SELECT user_id FROM users WHERE google_sub LIKE :s",
        "subs": "SELECT google_sub FROM users WHERE google_sub LIKE :s",
        "teams": "SELECT team_id FROM teams WHERE org_id = :o",
        "accounts": "SELECT account_id FROM org_accounts WHERE org_id = :o",
        "plans": "SELECT catalog_id FROM plan_catalog WHERE org_id = :o",
        "projects": "SELECT project_id FROM projects WHERE owner_user_id IN (SELECT user_id FROM users WHERE google_sub LIKE :s)",
        "slugs": "SELECT slug FROM projects WHERE owner_user_id IN (SELECT user_id FROM users WHERE google_sub LIKE :s)",
        "jobs": "SELECT job_id FROM jobs WHERE project_id IN (SELECT project_id FROM projects WHERE owner_user_id IN "
                "(SELECT user_id FROM users WHERE google_sub LIKE :s))",
        "runs": "SELECT run_id FROM runs WHERE project_id IN (SELECT project_id FROM projects WHERE owner_user_id IN "
                "(SELECT user_id FROM users WHERE google_sub LIKE :s))",
        "emails": "SELECT email FROM users WHERE google_sub LIKE :s",
    }
    return {k: {r[0] for r in (await session.execute(text(sql), p)).all()} for k, sql in q.items()}


@pytest.fixture
async def copy_loaded(company, live):  # noqa: F811
    """The shared sample is loaded (by `company`); the salted copy is loaded next to it and removed again afterwards."""
    dc = salted(company["dc"], SALT)
    await load_demo_company(live, dc, org_id=COPY_ORG)
    yield dc
    await live.rollback()
    await reset_demo_org(live, COPY_ORG)
    await live.commit()


def test_the_default_company_is_unchanged_and_a_salted_copy_only_differs_in_ids_and_addresses():
    from datetime import date

    today = date(2026, 12, 2)
    base = build_demo_company(today=today)
    assert base.salt is None and salted(base, None) is base
    assert build_demo_company(today=today, salt=None).events == base.events
    assert seat_project_id(base, "p001") == "northwind-seat-p001"
    copy = build_demo_company(today=today, salt=SALT)
    assert copy.salt == SALT and base.salt is None  # the base was not touched by building a copy
    assert copy.events == base.events and copy.nodes == base.nodes and copy.stories == base.stories
    assert copy.projects == base.projects and copy.accounts == base.accounts and copy.personas == base.personas
    assert copy.company == base.company  # names stay readable
    pid = seat_project_id(copy, "p001")
    assert pid == f"northwind-{salt_token(SALT)}-seat-p001" and not pid.startswith("northwind-seat-") and len(pid) <= 40
    assert salt_token("alice") != salt_token("Alice ") and salt_token("a b!") == salt_token("a b!")
    assert seat_project_id(salted(base, "x" * 200), "p001").count("-") == 4 and len(seat_project_id(salted(base, "x" * 200), "p001")) <= 40
    mails = [p["email"] for p in copy.people + copy.former_people] + [i["email"] for i in copy.invites]
    old = [p["email"] for p in base.people + base.former_people] + [i["email"] for i in base.invites]
    assert all(m.endswith("@example.invalid") for m in mails) and not set(mails) & set(old)
    assert len(set(mails)) == len(mails)
    assert copy == salted(copy, None) and salted(base, SALT) == copy  # same salt, same copy
    with pytest.raises(ValueError):
        salted(base, "  ")


async def test_a_salted_copy_loads_next_to_the_shared_sample_and_shares_nothing(company, live, copy_loaded):  # noqa: F811
    base_counts = await counts(live, DEMO_ORG_ID)
    copy_counts = await counts(live, COPY_ORG)
    assert copy_counts == base_counts, "the copy has exactly the same shape and size as the shared sample"
    assert base_counts["users"] == 81 and base_counts["runs"] > 10_000 and base_counts["projects"] == 80
    base_ids, copy_ids = await ids_of(live, DEMO_ORG_ID), await ids_of(live, COPY_ORG)
    for kind in base_ids:
        assert base_ids[kind] and len(base_ids[kind]) == len(copy_ids[kind]), kind
        assert not base_ids[kind] & copy_ids[kind], f"the two companies share {kind}"
    assert all(p.startswith("northwind-seat-") for p in base_ids["projects"])
    assert all(p.startswith(f"northwind-{salt_token(SALT)}-seat-") for p in copy_ids["projects"])
    assert all(e.endswith("@example.invalid") for e in copy_ids["emails"])
    assert (await live.get(Organisation, COPY_ORG)).is_synthetic


async def test_reloading_the_copy_twice_is_idempotent_and_never_touches_the_shared_sample(company, live, copy_loaded):  # noqa: F811
    base_before, base_ids_before = await counts(live, DEMO_ORG_ID), await ids_of(live, DEMO_ORG_ID)
    first, first_ids = await counts(live, COPY_ORG), await ids_of(live, COPY_ORG)
    for _ in range(2):
        await load_demo_company(live, copy_loaded, org_id=COPY_ORG)
        assert await counts(live, COPY_ORG) == first
        assert await counts(live, DEMO_ORG_ID) == base_before
    again = await ids_of(live, COPY_ORG)
    for kind in ("users", "subs", "projects", "slugs", "jobs", "runs", "emails"):  # fixed ids: the same after a reload
        assert again[kind] == first_ids[kind], kind
    assert await ids_of(live, DEMO_ORG_ID) == base_ids_before
    # and the other way round: reloading the shared sample leaves the copy alone
    await load_demo_company(live, company["dc"])
    assert await counts(live, COPY_ORG) == first and await counts(live, DEMO_ORG_ID) == base_before
    base_again = await ids_of(live, DEMO_ORG_ID)  # group, account and plan ids are made fresh by the database on every load
    for kind in ("users", "subs", "projects", "slugs", "jobs", "runs", "emails"):
        assert base_again[kind] == base_ids_before[kind], kind
    copy_again = await ids_of(live, COPY_ORG)
    assert all(copy_again[k] == again[k] for k in ("users", "subs", "projects", "slugs", "jobs", "runs", "emails"))
    # the shared sample still passes the safety check the live site runs on it
    assert await portal_demo.demo_org_problem(live, DEMO_ORG_ID) is None
    # removing the copy removes only the copy
    assert await reset_demo_org(live, COPY_ORG) is True
    await live.commit()
    assert await counts(live, DEMO_ORG_ID) == base_before and (await counts(live, COPY_ORG))["users"] == 0
    assert await live.get(Organisation, COPY_ORG) is None


async def test_attach_owner_adds_only_an_existing_person_and_is_idempotent(company, live, copy_loaded):  # noqa: F811
    ghost = uuid.uuid4()
    with pytest.raises(DemoLoadRefused):
        await attach_owner(live, COPY_ORG, ghost)
    assert (await live.execute(select(func.count()).select_from(User).where(User.user_id == ghost))).scalar_one() == 0
    with pytest.raises(DemoLoadRefused):
        await attach_owner(live, uuid.uuid4(), (await live.execute(select(User.user_id).limit(1))).scalar_one())
    real = SimpleNamespace(user_id=uuid.uuid4())
    await live.execute(text("DELETE FROM users WHERE google_sub = 'test-real-owner'"))  # a leftover of an earlier, aborted run
    await live.execute(insert(User), [{"user_id": real.user_id, "google_sub": "test-real-owner", "email": OWNER, "name": "Copy Owner",
                                       "ui_flags": {}, "session_epoch": 0}])
    await live.commit()
    try:
        users_before = (await live.execute(select(func.count()).select_from(User))).scalar_one()
        await attach_owner(live, COPY_ORG, real.user_id)
        await attach_owner(live, COPY_ORG, real.user_id)  # again: no second row, no error
        rows = (await live.execute(select(Membership).where(Membership.org_id == COPY_ORG, Membership.user_id == real.user_id))).scalars().all()
        assert len(rows) == 1 and rows[0].role == "admin" and rows[0].status == "active"
        assert (await live.execute(select(func.count()).select_from(User))).scalar_one() == users_before  # never creates a user
        rows[0].status, rows[0].ended_reason, rows[0].ended_at = "ended", "removed", datetime.now(UTC)
        await live.commit()
        await attach_owner(live, COPY_ORG, real.user_id)  # an ended membership is brought back
        await live.refresh(rows[0])
        assert rows[0].status == "active" and rows[0].ended_reason is None
        with pytest.raises(DemoLoadRefused):
            await attach_owner(live, COPY_ORG, real.user_id, role="owner")
        assert (await live.execute(select(func.count()).select_from(Membership).where(
            Membership.org_id == DEMO_ORG_ID, Membership.user_id == real.user_id))).scalar_one() == 0
        # what an owner can make inside their own copy (a join code, a privacy-mode request) does not block the next reload
        await live.execute(text(
            "INSERT INTO join_codes (code_hash, org_id, team_id, user_id, role, expires_at) SELECT 'salted-copy-test', :o, team_id, :u, "
            "'member', now() + interval '1 day' FROM teams WHERE org_id = :o LIMIT 1"), {"o": COPY_ORG, "u": real.user_id})
        await live.execute(text(
            "INSERT INTO org_privacy_changes (org_id, changed_by, from_mode, to_mode, min_group, notice_version_required) "
            "SELECT :o, :u, privacy_mode, privacy_mode, 5, '4' FROM organisations WHERE org_id = :o"), {"o": COPY_ORG, "u": real.user_id})
        await live.commit()
        # the real person survives a reload of their copy (only the made-up people are removed); they must be attached again
        await load_demo_company(live, copy_loaded, org_id=COPY_ORG)
        assert (await live.get(User, real.user_id)) is not None
        assert (await live.get(Membership, (COPY_ORG, real.user_id))) is None
    finally:
        await live.rollback()
        await live.execute(text("DELETE FROM users WHERE user_id = :u"), {"u": real.user_id})
        await live.commit()


def label(item) -> str:
    """What a list item is about (never an id), so the two companies' lists are compared like with like: the database makes fresh group
    ids on every load, and lists ordered by id come out in a different order."""
    if not isinstance(item, dict):
        return ""
    return "|".join(str(item.get(k) or "") for k in ("name", "group_name", "kind", "title", "key", "day"))


def shape(value):
    """The structure of a JSON answer: keys, types and list lengths, but not ids or values."""
    if isinstance(value, dict):
        return {k: shape(v) for k, v in sorted(value.items())}
    if isinstance(value, list):
        return [shape(v) for v in sorted(value, key=label)]
    return "str" if value is None else type(value).__name__  # an optional note is text or nothing: the same shape


def differences(a, b, path="") -> list[str]:
    """Where two shapes differ, as readable paths (so a failure says exactly what is different)."""
    if isinstance(a, dict) and isinstance(b, dict):
        out = [f"{path}/{k}: only on one side" for k in set(a) ^ set(b)]
        for k in set(a) & set(b):
            out += differences(a[k], b[k], f"{path}/{k}")
        return out
    if isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            return [f"{path}: {len(a)} items against {len(b)}"]
        return [d for n, (x, y) in enumerate(zip(a, b, strict=True)) for d in differences(x, y, f"{path}[{n}]")]
    return [] if a == b else [f"{path}: {a} against {b}"]


async def test_the_portal_answers_the_same_for_the_copy_and_the_real_owner_is_not_in_the_shared_sample(company, live, copy_loaded, monkeypatch):  # noqa: F811
    org_base, org_copy = str(DEMO_ORG_ID), str(COPY_ORG)
    monkeypatch.setenv("DEMO_ORG_ID", org_base)
    monkeypatch.setenv("DEMO_ORG_IS_SYNTHETIC", "true")
    monkeypatch.setenv("DEV_LOGIN", "true")
    portal_demo.reset_demo_state()
    portal_story.clear_cache()
    owner_id = None
    null_plans_before = (await live.execute(text("SELECT count(*) FROM plan_catalog WHERE org_id IS NULL"))).scalar_one()
    try:
        async with SampleClient(company["url"]) as web:
            # the real owner signs in (dev login creates the real person) and is attached to the copy as an admin
            signed = await web.post("/auth/dev/login", json={"email": OWNER, "name": "Copy Owner"})
            assert signed.status_code == 200, signed.text
            owner_id = uuid.UUID(signed.json()["user_id"])
            await attach_owner(live, COPY_ORG, owner_id, "admin")
            for org in (COPY_ORG, DEMO_ORG_ID):  # both trend tables worked out from the same moment
                await portal_trends.refresh(live, org)
            await live.commit()
            portal_story.clear_cache()
            answers = {}
            for name in ("home", "tree", "advisor", "alerts"):
                r = await web.get(f"/v1/organisations/{org_copy}/{name}")
                assert r.status_code == 200, (name, r.text[:300])
                answers[name] = r.json()
            members = (await web.get(f"/v1/organisations/{org_copy}/members")).json()
            assert len(members) == 81 and any(m["email"] == OWNER and m["role"] == "admin" for m in members)
            assert (await web.get(f"/v1/organisations/{org_base}/home")).status_code in (401, 403, 404)  # the owner is not in the shared sample

            # the shared sample, read as its own made-up admin
            web.cookies.clear()
            portal_demo.REQUESTS.clear()
            assert (await web.post("/v1/demo/session", json={"persona": "admin"})).status_code == 200
            portal_story.clear_cache()
            base = {}
            for name in ("home", "tree", "advisor", "alerts"):
                r = await web.get(f"/v1/organisations/{org_base}/{name}")
                assert r.status_code == 200, (name, r.text[:300])
                base[name] = r.json()
            base_members = (await web.get(f"/v1/organisations/{org_base}/members")).json()
            assert len(base_members) == 80 and all(m["email"].endswith("@example.invalid") for m in base_members)
            assert OWNER not in {m["email"] for m in base_members}

        for name in answers:
            assert differences(shape(answers[name]), shape(base[name]), name) == []
        assert [t["key"] for t in answers["home"]["tiles"]] == [t["key"] for t in base["home"]["tiles"]]
        assert answers["home"]["alert_count"] == base["home"]["alert_count"]
        assert sorted(a["kind"] for a in answers["alerts"]["alerts"]) == sorted(a["kind"] for a in base["alerts"]["alerts"])
        assert sorted(r["group_name"] for r in answers["advisor"]["rows"]) == sorted(r["group_name"] for r in base["advisor"]["rows"])
        assert sorted(g["name"] for g in answers["tree"]["groups"]) == sorted(g["name"] for g in base["tree"]["groups"])
        assert answers["advisor"]["saving_low_usd"] == base["advisor"]["saving_low_usd"]
        # no id in the copy's answers belongs to the shared sample
        copy_team_ids = {g["group_id"] for g in answers["tree"]["groups"]}
        assert copy_team_ids and not copy_team_ids & {g["group_id"] for g in base["tree"]["groups"]}
    finally:
        portal_demo.reset_demo_state()
        portal_story.clear_cache()
        await live.rollback()
        if not null_plans_before:  # reading the advisor may seed the shared plan list; leave the database as it was found
            await live.execute(text("DELETE FROM plan_catalog WHERE org_id IS NULL"))
            await live.commit()
        if owner_id is not None:
            await live.execute(text("DELETE FROM users WHERE user_id = :u"), {"u": owner_id})
            await live.commit()
