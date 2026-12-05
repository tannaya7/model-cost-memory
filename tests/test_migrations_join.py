"""Migration 0056 (join codes, the seat project's company link, re-showable invite links) on a populated database: it adds only, keeps every
existing invite and seat project, and rolls back and forward again."""

import asyncio
import uuid
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text

from ._join_helpers import PEOPLE, mint, world
from ._teams_helpers import sign_in

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def _dev(monkeypatch):
    monkeypatch.setenv("DEV_LOGIN", "true")


@pytest.fixture
def alembic_run(migrated_url, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", migrated_url)
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    return lambda action, rev: asyncio.to_thread(getattr(command, action), cfg, rev)


async def columns(conn, table):
    return {r[0] for r in (await conn.execute(text("SELECT column_name FROM information_schema.columns WHERE table_name=:t"), {"t": table})).all()}


async def has_table(conn, name):
    return (await conn.execute(text("SELECT to_regclass(:n)"), {"n": name})).scalar_one() is not None


def test_there_is_exactly_one_head_and_0056_is_behind_it():
    from alembic.script import ScriptDirectory

    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    script = ScriptDirectory.from_config(cfg)
    heads = script.get_heads()
    assert len(heads) == 1  # later migrations may move the head on; 0056 must stay in its history
    assert "0056" in {rev.revision for rev in script.iterate_revisions(heads[0], "base")}


async def test_a_populated_database_keeps_its_invites_and_seat_projects_through_down_and_up(client, session, engine, alembic_run):
    org, ids, g = await world(client, session)
    await sign_in(client, PEOPLE["owner"])
    made = (await client.post(f"/v1/organisations/{org}/invites", json={"email": "pending@example.com", "role": "member", "team_id": g["sales"]})).json()
    code = await mint(client, org, "member")
    assert (await client.post("/v1/join/exchange", json={"code": code})).status_code == 200
    await mint(client, org, "sales")  # an unused code, which a downgrade may drop
    async with engine.connect() as conn:
        invites = (await conn.execute(text("SELECT invite_id::text, email, token_hash, team_id::text FROM org_invites ORDER BY email"))).all()
        seats = (await conn.execute(text("SELECT project_id, owner_user_id::text, contributes_to_team_id::text FROM projects WHERE kind = 'seat'"))).all()
        assert len(seats) == 1 and (await conn.execute(text("SELECT count(*) FROM join_codes"))).scalar_one() == 2
        assert (await conn.execute(text("SELECT token_enc IS NOT NULL FROM org_invites WHERE email = 'pending@example.com'"))).scalar_one()
    try:
        await alembic_run("downgrade", "0055")
        async with engine.connect() as conn:
            assert not await has_table(conn, "join_codes")
            assert "seat_org_id" not in await columns(conn, "projects")
            assert not ({"token_enc", "refreshed_at"} & await columns(conn, "org_invites"))
            assert (await conn.execute(text("SELECT invite_id::text, email, token_hash, team_id::text FROM org_invites ORDER BY email"))).all() == invites
            assert (await conn.execute(text("SELECT project_id, owner_user_id::text, contributes_to_team_id::text FROM projects WHERE kind = 'seat'"))).all() == seats
        await alembic_run("upgrade", "head")
        async with engine.connect() as conn:
            assert await has_table(conn, "join_codes") and (await conn.execute(text("SELECT count(*) FROM join_codes"))).scalar_one() == 0
            assert {"token_enc", "refreshed_at"} <= await columns(conn, "org_invites")
            assert (await conn.execute(text("SELECT invite_id::text, email, token_hash, team_id::text FROM org_invites ORDER BY email"))).all() == invites
            assert (await conn.execute(text("SELECT count(*) FROM org_invites WHERE token_enc IS NOT NULL"))).scalar_one() == 0  # old links cannot be shown again
            # the seat project is linked again to the company of the group it counts toward
            assert (await conn.execute(text("SELECT seat_org_id::text FROM projects WHERE kind = 'seat'"))).scalars().all() == [org]
        # an invite made before the step still works and can get a new link
        await sign_in(client, PEOPLE["owner"])
        assert (await client.post(f"/v1/organisations/{org}/invites/{made['invite']['invite_id']}/refresh")).json()["link"].startswith("/join/")
        # a person who joined before the round trip joins again onto the SAME seat project, not a second one
        again = await mint(client, org, "member")
        assert (await client.post("/v1/join/exchange", json={"code": again})).status_code == 200
        async with engine.connect() as conn:
            assert (await conn.execute(text("SELECT count(*) FROM projects WHERE kind = 'seat'"))).scalar_one() == 1
    finally:
        await alembic_run("upgrade", "head")


async def test_the_database_itself_refuses_a_second_seat_project_per_person_and_company_and_a_bad_role(client, session, engine):
    org, ids, g = await world(client, session)
    ins = ("INSERT INTO projects (project_id, slug, api_key_hash, owner_user_id, kind, seat_org_id) "
           "VALUES (:p, :p, 'h', :u, 'seat', :o)")
    async with engine.begin() as conn:
        await conn.execute(text(ins), {"p": "seat-aaaaaaaa", "u": ids["member"], "o": org})
        await conn.execute(text(ins), {"p": "seat-bbbbbbbb", "u": ids["sales"], "o": org})  # another person: fine
    with pytest.raises(Exception, match="uq_projects_seat"):
        async with engine.begin() as conn:
            await conn.execute(text(ins), {"p": "seat-cccccccc", "u": ids["member"], "o": org})
    with pytest.raises(Exception, match="join_codes_role_check"):
        async with engine.begin() as conn:
            await conn.execute(text("INSERT INTO join_codes (code_hash, org_id, user_id, role, expires_at) VALUES (:h, :o, :u, 'boss', now())"),
                               {"h": uuid.uuid4().hex, "o": org, "u": ids["member"]})
    with pytest.raises(Exception, match="join_codes_code_hash_key"):  # one hash, one code
        async with engine.begin() as conn:
            for _ in range(2):
                await conn.execute(text("INSERT INTO join_codes (code_hash, org_id, user_id, role, expires_at) VALUES ('same', :o, :u, 'member', now())"),
                                   {"o": org, "u": ids["member"]})
