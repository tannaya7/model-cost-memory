"""Accounts, seat groups and the plan catalog: the tables work, and the seed loader is safe to run again and again."""

import json
import tomllib
from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from agent_memory.catalog import plans_loader
from agent_memory.models import (
    AdvisorScenario, AdvisorSetting, OrgAccount, OrgAccountNode, Organisation, PlanAdviceSnapshot, PlanCatalog, Project, Team, TeamExtraUsage,
    TeamLimit,
)

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
async def _clean_catalog(engine):
    async with engine.begin() as conn:  # global rows (no company) survive the per-test truncate, so clear them here
        await conn.execute(text("TRUNCATE plan_catalog CASCADE"))
    yield
    async with engine.begin() as conn:
        await conn.execute(text("TRUNCATE plan_catalog CASCADE"))


async def test_accounts_seat_groups_and_links_round_trip(session):
    org = Organisation(name="Acme")
    session.add(org)
    await session.flush()
    team = Team(org_id=org.org_id, name="Product")
    plan = PlanCatalog(org_id=None, plan_key="p1", provider="acme-ai", name="Pro", seat_kind="individual", fee_usd_month=20)
    session.add_all([team, plan])
    await session.flush()
    account = OrgAccount(org_id=org.org_id, name="Product seats", provider="acme-ai", kind="seat_group", plan_id=plan.catalog_id, seats=6,
                         home_node_id=team.team_id)
    session.add(account)
    await session.flush()
    seat = OrgAccountNode(account_id=account.account_id, node_id=team.team_id, seats=6)
    session.add(seat)
    await session.flush()
    session.add(Project(project_id="proj-1", api_key_hash="x", organisation_id=org.org_id, team_id=team.team_id, account_id=account.account_id))
    session.add(TeamLimit(team_id=team.team_id, window_hours=168, resets_at=date(2030, 1, 1), measure="PERCENT", seat_group_id=seat.seat_group_id))
    session.add_all([TeamExtraUsage(team_id=team.team_id, month=date(2026, 11, 1), extra_usage_usd=12),
                     AdvisorSetting(org_id=org.org_id, team_id=team.team_id),
                     AdvisorScenario(org_id=org.org_id, name="Product to Pro", choices={"x": 1}),
                     PlanAdviceSnapshot(org_id=org.org_id, team_id=team.team_id, recommended_plan_id=plan.catalog_id, confidence="medium")])
    await session.commit()
    org_id, team_id, account_id, seat_id = org.org_id, team.team_id, account.account_id, seat.seat_group_id
    session.expunge_all()
    got = await session.get(OrgAccount, account_id)
    assert got.billing_cadence == "monthly" and got.archived_at is None and got.seats == 6
    assert (await session.get(OrgAccountNode, seat_id)).effective_from is not None
    assert float((await session.get(AdvisorSetting, (org_id, team_id))).skew_k) == 1.6
    assert (await session.get(Project, "proj-1")).account_id == account_id and (await session.get(Project, "proj-1")).kind == "normal"
    assert (await session.get(Organisation, org_id)).privacy_mode == "protected"


async def test_catalog_rules_are_enforced_by_the_database(session):
    session.add(PlanCatalog(org_id=None, plan_key="same", provider="a", name="One", seat_kind="individual"))
    await session.commit()
    session.add(PlanCatalog(org_id=None, plan_key="same", provider="a", name="Two", seat_kind="individual"))
    with pytest.raises(IntegrityError):  # one global row per plan key
        await session.commit()
    await session.rollback()
    session.add(PlanCatalog(org_id=None, plan_key="odd", provider="a", name="Odd", seat_kind="mystery"))
    with pytest.raises(IntegrityError):
        await session.commit()
    await session.rollback()
    org = Organisation(name="Acme")
    session.add(org)
    await session.flush()
    session.add(PlanCatalog(org_id=org.org_id, plan_key="same", provider="a", name="Mine", seat_kind="individual"))
    await session.commit()  # a company may reuse a key: its own row, not the global one


def test_the_seed_file_follows_the_price_rule_and_ships_with_the_package():
    plans = plans_loader.read_seed()
    assert len(plans) == 13
    priced = [p for p in plans if p["fee_usd_month"] is not None]
    unpriced = [p for p in plans if p["fee_usd_month"] is None]
    assert len(priced) == 7 and len(unpriced) == 6
    assert all(p["label"] == "type the price" for p in unpriced) and all(p["label"] is None for p in priced)
    assert all(p["source_url"] and p["as_of"] for p in priced)  # a dated source on every price
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf8"))
    assert "catalog/plans_seed.json" in pyproject["tool"]["setuptools"]["package-data"]["agent_memory"]
    assert plans_loader.SEED_PATH.exists()


async def test_loading_the_seed_twice_changes_nothing(session):
    n = await plans_loader.load_plan_seed(session)
    assert n == 13
    first = (await session.execute(text("SELECT plan_key, fee_usd_month, label, catalog_id::text, created_at FROM plan_catalog ORDER BY plan_key"))).all()
    assert len(first) == 13
    assert await plans_loader.load_plan_seed(session) == 13
    second = (await session.execute(text("SELECT plan_key, fee_usd_month, label, catalog_id::text, created_at FROM plan_catalog ORDER BY plan_key"))).all()
    assert second == first  # same rows, same ids: nothing was added or replaced
    rows = {r.plan_key: r for r in (await session.execute(select(PlanCatalog))).scalars()}
    assert float(rows["claude_pro"].fee_usd_month) == 20 and rows["claude_pro"].org_id is None
    assert rows["chatgpt_plus"].fee_usd_month is None and rows["chatgpt_plus"].label == "type the price"  # no invented price
    assert rows["copilot_pro"].allowance_source == "published" and rows["copilot_pro"].as_of == date(2026, 12, 2)


async def test_the_loader_updates_changed_rows_archives_dropped_ones_and_leaves_company_rows_alone(session, tmp_path):
    org = Organisation(name="Acme")
    session.add(org)
    await session.flush()
    org_id = org.org_id
    session.add(PlanCatalog(org_id=org_id, plan_key="claude_pro", provider="x", name="Our own", seat_kind="individual", fee_usd_month=1))
    await session.commit()
    await plans_loader.load_plan_seed(session)
    data = json.loads(plans_loader.SEED_PATH.read_text(encoding="utf8"))
    data["plans"] = [p for p in data["plans"] if p["plan_id"] != "cursor"]
    next(p for p in data["plans"] if p["plan_id"] == "claude_pro")["fee_usd_month"] = 22
    changed = tmp_path / "plans.json"
    changed.write_text(json.dumps(data), encoding="utf8")
    await plans_loader.load_plan_seed(session, changed)
    session.expire_all()
    by = {(r.org_id, r.plan_key): r for r in (await session.execute(select(PlanCatalog))).scalars()}
    assert float(by[(None, "claude_pro")].fee_usd_month) == 22
    assert by[(None, "cursor")].archived_at is not None and by[(None, "claude_pro")].archived_at is None
    mine = by[(org_id, "claude_pro")]
    assert float(mine.fee_usd_month) == 1 and mine.name == "Our own"
    await plans_loader.load_plan_seed(session)  # the original file brings the dropped plan back
    session.expire_all()
    assert (await session.execute(select(PlanCatalog.archived_at).where(PlanCatalog.org_id.is_(None), PlanCatalog.plan_key == "cursor"))).scalar_one() is None


def test_a_seed_that_breaks_the_price_rule_is_refused(tmp_path):
    bad = {"plans": [{"plan_id": "x", "provider": "p", "name": "n", "seat_kind": "individual", "fee_usd_month": None, "label": None}]}
    f = tmp_path / "bad.json"
    f.write_text(json.dumps(bad), encoding="utf8")
    with pytest.raises(ValueError, match="type the price"):
        plans_loader.read_seed(f)
    both = {"plans": [{"plan_id": "x", "provider": "p", "name": "n", "seat_kind": "individual", "fee_usd_month": 5, "label": "type the price"}]}
    f.write_text(json.dumps(both), encoding="utf8")
    with pytest.raises(ValueError, match="has a price"):
        plans_loader.read_seed(f)
    twice = {"plans": [{"plan_id": "x", "fee_usd_month": 5, "label": None}] * 2}
    f.write_text(json.dumps(twice), encoding="utf8")
    with pytest.raises(ValueError, match="twice"):
        plans_loader.read_seed(f)
