"""Migrations 0053 to 0055 (company layout, privacy mode, accounts and plans): a flat company of 200 teams upgrades with its numbers
unchanged, and the whole step rolls back and forward again. Real Postgres, made-up data."""

import asyncio
import json
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text

from ._teams_helpers import age_events, company, counting_member, make_team, seed, sign_in

ROOT = Path(__file__).resolve().parents[1]
NEW_TABLES = {"org_node_closure", "org_node_roles", "plan_catalog", "org_accounts", "org_account_nodes", "team_extra_usage",
              "advisor_settings", "advisor_scenarios", "plan_advice_snapshots"}
NEW_COLUMNS = {"teams": {"parent_id", "kind", "depth", "position"},
               "organisations": {"privacy_mode", "min_group", "small_mode_activated_at", "small_mode_activated_by", "is_synthetic"},
               "memberships": {"connected_at", "counted_via_join_at"},
               "projects": {"kind", "account_id"}, "team_limits": {"seat_group_id"}}


@pytest.fixture(autouse=True)
def _dev(monkeypatch):
    monkeypatch.setenv("DEV_LOGIN", "true")


@pytest.fixture
def alembic_run(migrated_url, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", migrated_url)
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    return lambda action, rev: asyncio.to_thread(getattr(command, action), cfg, rev)


async def tables(conn):
    return {r[0] for r in (await conn.execute(text("SELECT table_name FROM information_schema.tables WHERE table_schema='public'"))).all()}


async def columns(conn, table):
    return {r[0] for r in (await conn.execute(text("SELECT column_name FROM information_schema.columns WHERE table_name=:t"), {"t": table})).all()}


GOLDEN = """
SELECT t.team_id::text, count(r.run_id), coalesce(sum(r.tokens_in), 0), coalesce(sum(r.cost_usd), 0)::text
FROM teams t LEFT JOIN projects p ON p.contributes_to_team_id = t.team_id LEFT JOIN runs r ON r.project_id = p.project_id
GROUP BY t.team_id ORDER BY t.team_id
"""


async def test_a_flat_company_of_200_teams_keeps_its_numbers_and_the_step_round_trips(client, session, engine, alembic_run):
    org = await company(client, "Flat Co")
    busy = await make_team(client, org, "Engineering")
    for i in range(5):
        _uid, pid = await counting_member(client, org, f"e{i}@example.com", busy)
        await seed(session, pid, n=3, tokens=1000, cost=0.5)
    await age_events(session)
    async with engine.begin() as conn:  # 199 more flat teams, made straight in the table the way an old company would have them
        await conn.execute(text("INSERT INTO teams (org_id, name) SELECT :o, 'Team ' || g FROM generate_series(1, 199) g"), {"o": org})
    await sign_in(client, "owner@example.com")
    async with engine.connect() as conn:
        assert (await conn.execute(text("SELECT count(*) FROM teams"))).scalar_one() == 200
        golden = (await conn.execute(text(GOLDEN))).all()
    assert sum(row[1] for row in golden) == 15 and sum(1 for row in golden if row[1]) == 1
    usage_before = (await client.get(f"/v1/organisations/{org}/teams/usage")).text
    assert json.loads(usage_before)["teams"][0]["requests"] == 15  # a real, shown team, not an empty answer

    try:
        await alembic_run("downgrade", "0052")
        async with engine.connect() as conn:
            assert not (NEW_TABLES & await tables(conn))
            for table, cols in NEW_COLUMNS.items():
                assert not (cols & await columns(conn, table)), table
            idx = {r[0] for r in (await conn.execute(text("SELECT indexname FROM pg_indexes WHERE tablename='teams'"))).all()}
            assert "uq_teams_org_name" in idx and "uq_teams_org_parent_name" not in idx  # the old one-name-per-company rule is back
            assert (await conn.execute(text("SELECT count(*) FROM teams"))).scalar_one() == 200
            assert (await conn.execute(text(GOLDEN))).all() == golden  # numbers unchanged on the way down
        await alembic_run("upgrade", "head")
        async with engine.connect() as conn:
            assert NEW_TABLES <= await tables(conn)
            for table, cols in NEW_COLUMNS.items():
                assert cols <= await columns(conn, table), table
            # every team is a depth-1 group under the company, with its own closure row and nothing else
            assert (await conn.execute(text("SELECT count(*) FROM teams WHERE parent_id IS NULL AND depth = 1 AND position = 0 AND kind IS NULL"))).scalar_one() == 200
            assert (await conn.execute(text("SELECT count(*), count(*) FILTER (WHERE depth = 0 AND ancestor_id = descendant_id) FROM org_node_closure"))).one() == (200, 200)
            assert (await conn.execute(text(GOLDEN))).all() == golden  # numbers unchanged on the way up
            assert (await conn.execute(text("SELECT privacy_mode, min_group, is_synthetic FROM organisations"))).one() == ("protected", 5, False)
            assert (await conn.execute(text("SELECT DISTINCT kind FROM projects"))).scalars().all() == ["normal"]
        usage_after = (await client.get(f"/v1/organisations/{org}/teams/usage")).text
        assert usage_after == usage_before  # byte for byte the same answer
        assert (await client.get(f"/v1/organisations/{org}/teams")).status_code == 200
    finally:
        await alembic_run("upgrade", "head")


async def test_each_step_rolls_back_and_forward_on_its_own(engine, alembic_run):
    try:
        await alembic_run("downgrade", "0054")
        async with engine.connect() as conn:
            found = await tables(conn)
            assert "plan_catalog" not in found and "org_node_closure" in found
            assert "account_id" not in await columns(conn, "projects") and "kind" in await columns(conn, "projects")
        await alembic_run("downgrade", "0053")
        async with engine.connect() as conn:
            assert "privacy_mode" not in await columns(conn, "organisations") and "org_node_roles" in await tables(conn)
        await alembic_run("downgrade", "0052")
        await alembic_run("upgrade", "0053")
        await alembic_run("upgrade", "head")
        async with engine.connect() as conn:
            assert NEW_TABLES <= await tables(conn)
    finally:
        await alembic_run("upgrade", "head")


async def test_downgrade_says_so_in_plain_words_when_two_branches_share_a_name(client, engine, alembic_run):
    org = await company(client, "Branchy")
    async with engine.begin() as conn:
        a = (await conn.execute(text("INSERT INTO teams (org_id, name) VALUES (:o, 'Tech') RETURNING team_id"), {"o": org})).scalar_one()
        await conn.execute(text("INSERT INTO teams (org_id, name, parent_id, depth) VALUES (:o, 'Tech', :a, 2)"), {"o": org, "a": a})
    try:
        with pytest.raises(Exception, match="share a name"):
            await alembic_run("downgrade", "0052")
    finally:
        await alembic_run("upgrade", "head")
        async with engine.begin() as conn:
            await conn.execute(text("DELETE FROM org_node_closure"))
            await conn.execute(text("DELETE FROM teams"))


async def test_the_database_refuses_a_group_that_is_its_own_parent_or_too_deep(engine, client):
    org = await company(client, "Rules")
    async with engine.begin() as conn:
        t = (await conn.execute(text("INSERT INTO teams (org_id, name) VALUES (:o, 'A') RETURNING team_id"), {"o": org})).scalar_one()
    for sql in ("UPDATE teams SET parent_id = team_id WHERE team_id = :t", "UPDATE teams SET depth = 7 WHERE team_id = :t"):
        with pytest.raises(Exception, match="teams_no_self_parent|teams_depth_check"):
            async with engine.begin() as conn:
                await conn.execute(text(sql), {"t": t})
    with pytest.raises(Exception, match="organisations_min_group_check"):
        async with engine.begin() as conn:
            await conn.execute(text("UPDATE organisations SET min_group = 2"))
