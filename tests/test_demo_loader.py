"""The loader: builds Northwind end to end, is repeatable, refuses a missing model, and never touches a shared table."""

from datetime import date

import pytest
from sqlalchemy import func, select, text

from agent_memory.models import (
    Membership,
    OrgInvite,
    OrgNodeRole,
    Organisation,
    PlanCatalog,
    Project,
    Run,
    Team,
    User,
)
from agent_memory.simulation.demo_company import MODEL_PRICES, build_demo_company
from agent_memory.simulation.demo_loader import (
    DEMO_ORG_ID,
    DemoLoadRefused,
    MissingModels,
    load_demo_company,
    models_missing,
    reset_demo_org,
)
from tests.demo_support import add_models, company, live, loaded_company  # noqa: F401

pytestmark = pytest.mark.filterwarnings("ignore")
SHARED = ("model_catalog", "price_versions", "model_prices", "official_prices", "price_sources", "notice_sources", "news_items")


async def _count(session, table) -> int:
    return (await session.execute(text(f"SELECT count(*) FROM {table}"))).scalar_one()


def test_northwind_loads_end_to_end_in_under_five_minutes(company):
    info = company
    print(f"LOAD SECONDS {info['seconds']:.1f}")
    assert info["seconds"] < 300
    assert info["report"].people == 80 and info["report"].groups == 35
    assert info["report"].runs > 10_000


async def test_the_loaded_company_has_the_promised_shape(company, live):
    session = live
    org = await session.get(Organisation, DEMO_ORG_ID)
    assert org.is_synthetic and org.name == "Northwind Labs"
    active = (await session.execute(select(func.count()).select_from(Membership).where(
        Membership.org_id == DEMO_ORG_ID, Membership.status == "active"))).scalar_one()
    left = (await session.execute(select(Membership).where(Membership.org_id == DEMO_ORG_ID, Membership.status == "ended"))).scalars().all()
    assert active == 80 and len(left) == 1 and left[0].ended_reason == "left"
    emails = (await session.execute(select(User.email).join(Membership, Membership.user_id == User.user_id).where(
        Membership.org_id == DEMO_ORG_ID))).scalars().all()
    assert len(emails) == 81 and all(e.endswith("@example.invalid") for e in emails)
    depths = dict((await session.execute(text("SELECT depth, count(*) FROM teams WHERE org_id = :o GROUP BY depth"), {"o": DEMO_ORG_ID})).all())
    assert depths == {1: 6, 2: 12, 3: 17}
    assert await _count(session, "org_node_closure") > 35
    from agent_memory.auth.tree import closure_is_consistent
    assert await closure_is_consistent(session, DEMO_ORG_ID)
    accounts = (await session.execute(text("SELECT kind, count(*) FROM org_accounts WHERE org_id = :o GROUP BY kind"), {"o": DEMO_ORG_ID})).all()
    assert dict(accounts) == {"api_key": 1, "seat_group": 4}
    assert (await session.execute(text("SELECT count(*) FROM org_account_nodes"))).scalar_one() >= 10
    assert await _count(session, "team_limits") == 1 and await _count(session, "team_extra_usage") > 0
    states = dict((await session.execute(select(OrgInvite.revoked_at.is_(None), func.count()).where(OrgInvite.org_id == DEMO_ORG_ID).group_by(
        OrgInvite.revoked_at.is_(None)))).all())
    assert states == {True: 1, False: 1}  # one pending, one withdrawn
    manager = (await session.execute(select(OrgNodeRole).where(OrgNodeRole.org_id == DEMO_ORG_ID))).scalar_one()
    assert (await session.get(Team, manager.node_id)).name == "Support"
    assert await _count(session, "team_usage_archive") > 0  # the leaver's totals, with nobody attached
    seat = (await session.execute(select(Project).where(Project.kind == "seat"))).scalars().all()
    assert len(seat) == 80 and all(p.organisation_id is None and p.contributes_to_team_id for p in seat)


async def test_costs_are_worked_out_by_the_product_and_no_text_exists(company, live):
    session, dc = live, company["dc"]
    total = (await session.execute(select(func.sum(Run.cost_usd)).where(Run.project_id.like("northwind-seat-%")))).scalar_one()
    leaver = sum(e["cost_usd"] for e in dc.events if e["person_id"] == "x001")
    assert abs(float(total) - (sum(e["cost_usd"] for e in dc.events) - leaver)) < 5  # rounding only
    odd = (await session.execute(select(func.count()).select_from(Run).where(
        Run.project_id.like("northwind-seat-%"),
        (Run.prompt.is_not(None)) | (Run.output.is_not(None)) | (Run.tool_calls.is_not(None)) | (Run.price_status != "PRICED")
        | (Run.cost_usd.is_(None)) | (Run.content_removed_at.is_(None))))).scalar_one()
    assert odd == 0
    newest = (await session.execute(select(func.max(Run.created_at)))).scalar_one()
    assert (date.today() - newest.date()).days == 1  # the last day is yesterday
    assert (await session.execute(select(func.count()).select_from(Run).where(Run.state != "CAPTURED"))).scalar_one() == 0


async def test_loading_again_gives_the_same_company_and_touches_nothing_shared(company, live):
    session, info = live, company
    dc = info["dc"]
    before_shared = {t: await _count(session, t) for t in SHARED}
    runs = (await session.execute(select(func.count()).select_from(Run))).scalar_one()
    cost = (await session.execute(select(func.sum(Run.cost_usd)))).scalar_one()
    stranger = Organisation(name="A real company")
    session.add(stranger)
    real = User(google_sub="google|real", email="real@example.com")
    session.add(real)
    await session.commit()
    again = await load_demo_company(session, dc)
    assert again.runs == info["report"].runs
    assert (await session.execute(select(func.count()).select_from(Run))).scalar_one() == runs
    assert (await session.execute(select(func.sum(Run.cost_usd)))).scalar_one() == cost
    assert (await session.execute(select(func.count()).select_from(Team).where(Team.org_id == DEMO_ORG_ID))).scalar_one() == 35
    assert (await session.execute(select(func.count()).select_from(Organisation).where(Organisation.is_synthetic))).scalar_one() == 1
    assert (await session.get(Organisation, stranger.org_id)) is not None and (await session.get(User, real.user_id)) is not None
    assert {t: await _count(session, t) for t in SHARED} == before_shared
    assert (await session.execute(select(func.count()).select_from(PlanCatalog).where(PlanCatalog.org_id.is_(None)))).scalar_one() == 0
    await session.delete(stranger)
    await session.delete(real)
    await session.commit()


def test_the_script_refuses_a_database_that_is_not_on_this_computer(capsys):
    import importlib.util
    from pathlib import Path

    spec = importlib.util.spec_from_file_location("seed_demo_company", Path(__file__).parents[1] / "scripts" / "seed_demo_company.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.is_local_database("postgresql://u:p@127.0.0.1:5433/x") and mod.is_local_database("postgresql://u@localhost/x")
    assert not mod.is_local_database("postgresql://u:p@db.example.com/x")
    assert mod.main(["--database-url", "postgresql://u:p@db.example.com/x"]) == 2
    out = capsys.readouterr().out
    assert "not on this computer" in out and "--i-know-this-is-the-demo-database" in out and "Nothing was changed" in out
    assert mod.main(["--dry-run"]) == 0
    assert "Nothing was saved" in capsys.readouterr().out


async def test_a_missing_model_stops_the_load_and_names_it(session):
    await add_models(session)
    await session.execute(text("DELETE FROM model_catalog WHERE model = 'claude-haiku-5-5'"))
    await session.commit()
    dc = build_demo_company(today=date(2026, 12, 2))
    assert await models_missing(session, set(MODEL_PRICES)) == ["claude-haiku-5-5"]
    with pytest.raises(MissingModels) as stop:
        await load_demo_company(session, dc)
    assert "claude-haiku-5-5" in str(stop.value) and "never adds models" in str(stop.value)
    assert (await session.get(Organisation, DEMO_ORG_ID)) is None  # nothing was written
    assert await _count(session, "model_catalog") == len(MODEL_PRICES) - 1  # and nothing was added to the shared list


async def test_a_model_without_a_price_in_force_counts_as_missing(session):
    await add_models(session)
    await session.execute(text("UPDATE price_versions SET effective_from = now() - interval '3 days', effective_to = now() - interval '1 day' WHERE model = 'claude-opus-5-5'"))
    await session.commit()
    assert "claude-opus-5-5" in await models_missing(session, set(MODEL_PRICES))


async def test_the_reset_refuses_a_company_that_is_not_marked_made_up(session):
    org = Organisation(name="A real company")
    session.add(org)
    await session.commit()
    with pytest.raises(DemoLoadRefused, match="not marked as made-up"):
        await reset_demo_org(session, org.org_id)
    assert (await session.get(Organisation, org.org_id)) is not None

# ruff: noqa: F811  (pytest fixtures are imported, then used by name)
