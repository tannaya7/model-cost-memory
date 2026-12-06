"""The Alembic baseline, the ORM and db/schema.sql all describe the same database."""

import uuid
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError

from agent_memory.models import Base, Job, Project, Run

SCHEMA_SQL = Path(__file__).resolve().parents[1] / "db" / "schema.sql"

COLUMNS = """
    SELECT table_name, column_name FROM information_schema.columns
    WHERE table_schema = :schema ORDER BY table_name, column_name
"""


async def columns(conn, schema: str) -> dict[str, set[str]]:
    out: dict[str, set[str]] = {}
    for table, column in (await conn.execute(text(COLUMNS), {"schema": schema})).all():
        out.setdefault(table, set()).add(column)
    return out


async def test_baseline_creates_the_seven_tables(engine):
    async with engine.connect() as conn:
        found = await columns(conn, "public")
    assert set(found) == set(Base.metadata.tables) | {"alembic_version"}


async def test_orm_models_match_the_migrated_database(engine):
    async with engine.connect() as conn:
        found = await columns(conn, "public")
    for name, table in Base.metadata.tables.items():
        assert found[name] == set(table.c.keys()), f"{name} differs between the ORM and the database"


async def test_schema_sql_matches_the_migration(engine):
    """Applying db/schema.sql by hand (the Neon psql path) gives the same tables and columns."""
    sql = SCHEMA_SQL.read_text(encoding="utf8")
    async with engine.begin() as conn:
        await conn.execute(text("DROP SCHEMA IF EXISTS sqlcheck CASCADE"))
        await conn.execute(text("CREATE SCHEMA sqlcheck"))
        await conn.execute(text("SET LOCAL search_path TO sqlcheck, public"))
        raw = await conn.get_raw_connection()
        await raw.driver_connection.execute(sql)
        by_hand = await columns(conn, "sqlcheck")
        migrated = await columns(conn, "public")
        await conn.execute(text("DROP SCHEMA sqlcheck CASCADE"))
    migrated.pop("alembic_version")
    assert by_hand == migrated


async def test_a_run_round_trips_with_its_defaults(session):
    session.add(Project(project_id="demo", api_key_hash="x"))
    await session.flush()  # no ORM relationships, so parents are flushed explicitly
    job = Job(project_id="demo", name="invoice-extract", check_kind="ANSWER_KEY", check_config={})
    session.add(job)
    await session.flush()
    run_id = uuid.uuid4()
    session.add(
        Run(run_id=run_id, job_id=job.job_id, project_id="demo", prompt="p", prompt_hash="h",
            model="m", model_version="v1")
    )
    await session.commit()
    session.expunge_all()

    row = await session.get(Run, run_id)
    assert row.outcome == "UNKNOWN"
    assert row.state == "CAPTURED"
    assert row.run_kind == "PRODUCTION"
    assert row.tokens_in == 0 and row.cache_read_tokens == 0
    assert row.created_at is not None


async def test_a_retried_send_does_not_create_a_second_run(session):
    session.add(Project(project_id="demo", api_key_hash="x"))
    await session.flush()  # no ORM relationships, so parents are flushed explicitly
    job = Job(project_id="demo", name="j", check_kind="SCHEMA", check_config={})
    session.add(job)
    await session.flush()
    values = dict(run_id=uuid.uuid4(), job_id=job.job_id, project_id="demo", prompt="p",
                  prompt_hash="h", model="m", model_version="v1")
    stmt = insert(Run).values(**values).on_conflict_do_nothing(index_elements=["run_id"])
    first = await session.execute(stmt)
    second = await session.execute(stmt)  # the SDK retried the same run
    await session.commit()
    assert first.rowcount == 1 and second.rowcount == 0
    count = (await session.execute(text("SELECT count(*) FROM runs"))).scalar_one()
    assert count == 1


async def test_the_database_rejects_bad_values(session):
    session.add(Project(project_id="demo", api_key_hash="x"))
    await session.flush()
    session.add(Job(project_id="demo", name="j", check_kind="NOT_A_KIND", check_config={}))
    with pytest.raises(IntegrityError):
        await session.commit()


async def test_runs_can_store_a_384_dimension_embedding_and_the_hnsw_index_exists(session):
    from agent_memory.models import EMBEDDING_DIM

    session.add(Project(project_id="demo", api_key_hash="x"))
    await session.flush()
    job = Job(project_id="demo", name="j", check_kind="LATE_LABEL", check_config={})
    session.add(job)
    await session.flush()
    run_id = uuid.uuid4()
    vector = [0.0] * EMBEDDING_DIM
    vector[0] = 1.0
    session.add(Run(run_id=run_id, job_id=job.job_id, project_id="demo", prompt="p", prompt_hash="h",
                    model="m", model_version="v", embedding=vector))
    await session.commit()
    session.expunge_all()
    assert list((await session.get(Run, run_id)).embedding)[:2] == [1.0, 0.0]
    index = (await session.execute(text(
        "SELECT indexdef FROM pg_indexes WHERE indexname = 'idx_runs_embedding'"))).scalar_one()
    assert "hnsw" in index and "vector_cosine_ops" in index


async def test_migration_0003_adds_the_embedding_model_and_the_tool_privacy_setting(session):
    cols = {
        (t, c) for t, c in (await session.execute(text(
            "SELECT table_name, column_name FROM information_schema.columns "
            "WHERE table_schema = 'public' AND column_name IN ('embedding_model', 'store_tool_arguments')"))).all()
    }
    assert cols == {("runs", "embedding_model"), ("projects", "store_tool_arguments")}
    default = (await session.execute(text(
        "SELECT column_default FROM information_schema.columns WHERE table_name = 'projects' "
        "AND column_name = 'store_tool_arguments'"))).scalar_one()
    assert default == "false"  # privacy by default: arguments are not kept unless a project opts in
    index = (await session.execute(text("SELECT indexdef FROM pg_indexes WHERE indexname = 'idx_runs_embedding_cache'"))).scalar_one()
    assert "WHERE (embedding IS NOT NULL)" in index


async def test_migration_0021_billing_mode_defaults_to_per_use_and_is_checked(session):
    default = (await session.execute(text(
        "SELECT column_default FROM information_schema.columns WHERE table_name = 'projects' "
        "AND column_name = 'billing_mode'"))).scalar_one()
    assert default == "'per_use'::text"
    session.add(Project(project_id="plain", api_key_hash="h"))
    await session.commit()
    assert (await session.execute(text("SELECT billing_mode FROM projects WHERE project_id = 'plain'"))).scalar_one() == "per_use"
    with pytest.raises(IntegrityError):
        await session.execute(text("UPDATE projects SET billing_mode = 'free' WHERE project_id = 'plain'"))
    await session.rollback()


async def test_migration_0023_ledger_columns_are_null_by_default_and_the_shape_is_checked(session):
    cols = {r[0] for r in (await session.execute(text(
        "SELECT column_name FROM information_schema.columns WHERE table_name = 'runs' AND column_name IN "
        "('usage_shape','usage_raw','reasoning_tokens','tool_use_input_tokens')"))).all()}
    assert cols == {"usage_shape", "usage_raw", "reasoning_tokens", "tool_use_input_tokens"}
    defaults = (await session.execute(text(
        "SELECT count(*) FROM information_schema.columns WHERE table_name = 'runs' AND column_name IN "
        "('usage_shape','usage_raw','reasoning_tokens','tool_use_input_tokens') AND column_default IS NOT NULL"))).scalar_one()
    assert defaults == 0  # NULL = not reported; a default would turn "unknown" into a value
    checks = (await session.execute(text(
        "SELECT count(*) FROM pg_constraint WHERE conname = 'runs_usage_shape_check'"))).scalar_one()
    assert checks == 1


async def test_0040_call_groups_upgrades_and_downgrades_and_refuses_while_runs_have_no_task(engine, migrated_url, monkeypatch):
    import asyncio
    import uuid as _uuid

    from alembic import command
    from alembic.config import Config

    root = Path(__file__).resolve().parents[1]
    monkeypatch.setenv("DATABASE_URL", migrated_url)
    cfg = Config(str(root / "alembic.ini"))
    cfg.set_main_option("script_location", str(root / "migrations"))
    gid = _uuid.uuid4()
    async with engine.begin() as conn:
        await conn.execute(text("INSERT INTO projects (project_id, slug, api_key_hash) VALUES ('g1', 'g1', 'h')"))
        await conn.execute(text("INSERT INTO call_groups (group_id, project_id, group_key) VALUES (:g, 'g1', 'k')"), {"g": gid})
        await conn.execute(text("INSERT INTO runs (run_id, group_id, project_id, prompt, prompt_hash, model, model_version) "
                                "VALUES (:r, :g, 'g1', 'p', 'h', 'm', 'v')"), {"r": _uuid.uuid4(), "g": gid})
    try:
        with pytest.raises(IntegrityError):  # a run must belong to a task or a group
            async with engine.begin() as conn:
                await conn.execute(text("INSERT INTO runs (run_id, project_id, prompt, prompt_hash, model, model_version) "
                                        "VALUES (:r, 'g1', 'p', 'h', 'm', 'v')"), {"r": _uuid.uuid4()})
        with pytest.raises(Exception, match="held in unnamed call groups"):
            await asyncio.to_thread(command.downgrade, cfg, "0039")
        async with engine.begin() as conn:
            await conn.execute(text("DELETE FROM runs WHERE project_id = 'g1'"))
        await asyncio.to_thread(command.downgrade, cfg, "0039")
        async with engine.connect() as conn:
            found = await columns(conn, "public")
        assert "call_groups" not in found and "group_id" not in found["runs"]
        await asyncio.to_thread(command.upgrade, cfg, "head")
        async with engine.connect() as conn:
            found = await columns(conn, "public")
        assert {"group_key", "key_id", "merged_into"} <= found["call_groups"] and "group_id" in found["runs"]
    finally:
        await asyncio.to_thread(command.upgrade, cfg, "head")
        async with engine.begin() as conn:
            await conn.execute(text("DELETE FROM runs WHERE project_id = 'g1'"))
            await conn.execute(text("DELETE FROM call_groups WHERE project_id = 'g1'"))
            await conn.execute(text("DELETE FROM projects WHERE project_id = 'g1'"))


async def test_0041_plan_fee_upgrades_and_downgrades_and_bounds_the_fee(engine, migrated_url, monkeypatch):
    import asyncio

    from alembic import command
    from alembic.config import Config

    root = Path(__file__).resolve().parents[1]
    monkeypatch.setenv("DATABASE_URL", migrated_url)
    cfg = Config(str(root / "alembic.ini"))
    cfg.set_main_option("script_location", str(root / "migrations"))
    async with engine.connect() as conn:
        assert "plan_fee_usd_month" in (await columns(conn, "public"))["projects"]
    try:
        async with engine.begin() as conn:
            await conn.execute(text("INSERT INTO projects (project_id, slug, api_key_hash, plan_fee_usd_month) VALUES ('pf1', 'pf1', 'h', 100000)"))
        for bad in (-1, 100000.01):
            with pytest.raises(IntegrityError):
                async with engine.begin() as conn:
                    await conn.execute(text("UPDATE projects SET plan_fee_usd_month = :v WHERE project_id = 'pf1'"), {"v": bad})
        await asyncio.to_thread(command.downgrade, cfg, "0040")
        async with engine.connect() as conn:
            assert "plan_fee_usd_month" not in (await columns(conn, "public"))["projects"]
        await asyncio.to_thread(command.upgrade, cfg, "head")
        async with engine.connect() as conn:
            assert "plan_fee_usd_month" in (await columns(conn, "public"))["projects"]
    finally:
        await asyncio.to_thread(command.upgrade, cfg, "head")
        async with engine.begin() as conn:
            await conn.execute(text("DELETE FROM projects WHERE project_id = 'pf1'"))


async def test_0042_plan_grandfathers_existing_projects_as_pro_and_is_checked(engine, migrated_url, monkeypatch):
    import asyncio

    from alembic import command
    from alembic.config import Config

    root = Path(__file__).resolve().parents[1]
    monkeypatch.setenv("DATABASE_URL", migrated_url)
    cfg = Config(str(root / "alembic.ini"))
    cfg.set_main_option("script_location", str(root / "migrations"))
    try:
        await asyncio.to_thread(command.downgrade, cfg, "0041")
        async with engine.begin() as conn:
            assert "plan" not in (await columns(conn, "public"))["projects"]
            await conn.execute(text("INSERT INTO projects (project_id, slug, api_key_hash) VALUES ('pl1', 'pl1', 'h')"))
        await asyncio.to_thread(command.upgrade, cfg, "0042")
        async with engine.connect() as conn:
            assert (await conn.execute(text("SELECT plan FROM projects WHERE project_id = 'pl1'"))).scalar_one() == "pro"
        with pytest.raises(IntegrityError):
            async with engine.begin() as conn:
                await conn.execute(text("UPDATE projects SET plan = 'gold' WHERE project_id = 'pl1'"))
    finally:
        await asyncio.to_thread(command.upgrade, cfg, "head")
        async with engine.begin() as conn:
            await conn.execute(text("DELETE FROM projects WHERE project_id = 'pl1'"))


async def test_0043_rules_checks_adds_the_kind_and_columns_and_downgrade_turns_rules_tasks_into_late_label(engine, migrated_url, monkeypatch):
    import asyncio
    import uuid as _uuid

    from alembic import command
    from alembic.config import Config

    root = Path(__file__).resolve().parents[1]
    monkeypatch.setenv("DATABASE_URL", migrated_url)
    cfg = Config(str(root / "alembic.ini"))
    cfg.set_main_option("script_location", str(root / "migrations"))
    job_id = _uuid.uuid4()
    async with engine.connect() as conn:
        found = await columns(conn, "public")
    assert "check_version" in found["jobs"] and "check_source" in found["runs"]
    try:
        async with engine.begin() as conn:
            await conn.execute(text("INSERT INTO projects (project_id, slug, api_key_hash) VALUES ('rc1', 'rc1', 'h')"))
            await conn.execute(text("INSERT INTO jobs (job_id, project_id, name, check_kind, check_config) "
                                    "VALUES (:j, 'rc1', 'judged', 'RULES', '{\"rules\": []}')"), {"j": job_id})
            await conn.execute(text("INSERT INTO runs (run_id, job_id, project_id, prompt, prompt_hash, model, model_version, outcome, check_source) "
                                    "VALUES (:r, :j, 'rc1', 'p', 'h', 'm', 'v', 'PASS', 'CLIENT_RULES')"), {"r": _uuid.uuid4(), "j": job_id})
            version = (await conn.execute(text("SELECT check_version FROM jobs WHERE job_id = :j"), {"j": job_id})).scalar_one()
        assert version == 1  # a new task starts at version 1
        with pytest.raises(IntegrityError):  # an unknown kind is still refused
            async with engine.begin() as conn:
                await conn.execute(text("UPDATE jobs SET check_kind = 'GUESS' WHERE job_id = :j"), {"j": job_id})
        await asyncio.to_thread(command.downgrade, cfg, "0042")
        async with engine.connect() as conn:
            found = await columns(conn, "public")
            row = (await conn.execute(text("SELECT check_kind, check_config::text FROM jobs WHERE job_id = :j"), {"j": job_id})).one()
            outcome = (await conn.execute(text("SELECT outcome FROM runs WHERE project_id = 'rc1'"))).scalar_one()
        assert "check_version" not in found["jobs"] and "check_source" not in found["runs"]
        assert tuple(row) == ("LATE_LABEL", "{}") and outcome == "PASS"  # the task is kept, its old results are untouched
        with pytest.raises(IntegrityError):  # the narrower constraint is back
            async with engine.begin() as conn:
                await conn.execute(text("UPDATE jobs SET check_kind = 'RULES' WHERE job_id = :j"), {"j": job_id})
        await asyncio.to_thread(command.upgrade, cfg, "head")
        async with engine.connect() as conn:
            found = await columns(conn, "public")
        assert "check_version" in found["jobs"] and "check_source" in found["runs"]
    finally:
        await asyncio.to_thread(command.upgrade, cfg, "head")
        async with engine.begin() as conn:
            await conn.execute(text("DELETE FROM runs WHERE project_id = 'rc1'"))
            await conn.execute(text("DELETE FROM jobs WHERE project_id = 'rc1'"))
            await conn.execute(text("DELETE FROM projects WHERE project_id = 'rc1'"))


async def test_email_tables_0050(session, engine):
    """The email outbox and suppression list exist with their rules, and a deleted project only unlinks its queued mail."""
    from agent_memory.models import EmailOutbox, EmailSuppression

    session.add(Project(project_id="mail-demo", api_key_hash="x"))
    await session.flush()
    session.add(EmailOutbox(kind="test", recipient_email="a@example.com", subject="s", body_text="t", category="digest",
                            dedupe_key="same", project_id="mail-demo"))
    session.add(EmailSuppression(email="a@example.com", category="digest"))
    await session.commit()
    row = (await session.execute(text("SELECT status, attempts FROM email_outbox"))).one()
    assert tuple(row) == ("pending", 0)
    session.add(EmailOutbox(kind="test", recipient_email="b@example.com", subject="s", body_text="t", category="digest", dedupe_key="same"))
    with pytest.raises(IntegrityError):
        await session.commit()
    await session.rollback()
    session.add(EmailOutbox(kind="test", recipient_email="b@example.com", subject="s", body_text="t", category="spam"))
    with pytest.raises(IntegrityError):
        await session.commit()
    await session.rollback()
    await session.execute(text("DELETE FROM projects WHERE project_id = 'mail-demo'"))
    await session.commit()
    assert (await session.execute(text("SELECT project_id FROM email_outbox"))).scalar_one() is None


async def test_0057_small_mode_gate_upgrades_and_downgrades_on_a_populated_database(engine, migrated_url, monkeypatch):
    import asyncio
    import uuid as _uuid

    from alembic import command
    from alembic.config import Config

    root = Path(__file__).resolve().parents[1]
    monkeypatch.setenv("DATABASE_URL", migrated_url)
    cfg = Config(str(root / "alembic.ini"))
    cfg.set_main_option("script_location", str(root / "migrations"))
    org, user = _uuid.uuid4(), _uuid.uuid4()
    async with engine.begin() as conn:
        await conn.execute(text("INSERT INTO users (user_id, google_sub, email) VALUES (:u, :s, 'a@example.com')"), {"u": user, "s": str(user)})
        await conn.execute(text("INSERT INTO organisations (org_id, name, privacy_mode, min_group) VALUES (:o, 'A', 'small', 4)"), {"o": org})
        await conn.execute(text("INSERT INTO org_privacy_changes (org_id, changed_by, from_mode, to_mode, min_group, notice_version_required) "
                                "VALUES (:o, :u, 'protected', 'small', 4, 'company-notice-4-small')"), {"o": org, "u": user})
    try:
        async with engine.connect() as conn:
            row = (await conn.execute(text("SELECT status, grace_days, effective_at FROM org_privacy_changes"))).one()
            assert tuple(row) == ("pending", 0, None)
            assert await conn.scalar(text("SELECT small_mode_grace_days FROM organisations")) == 0  # strict by default
        for bad in ("INSERT INTO org_privacy_changes (org_id, from_mode, to_mode, min_group, notice_version_required) "
                    "VALUES (:o, 'protected', 'small', 2, 'v')",  # below the floor
                    "INSERT INTO org_privacy_changes (org_id, from_mode, to_mode, min_group, notice_version_required) "
                    "VALUES (:o, 'protected', 'small', 3, 'v')",  # a second pending request
                    "UPDATE organisations SET small_mode_grace_days = 15 WHERE org_id = :o"):
            with pytest.raises(IntegrityError):
                async with engine.begin() as conn:
                    await conn.execute(text(bad), {"o": org})
        await asyncio.to_thread(command.downgrade, cfg, "0056")
        async with engine.connect() as conn:
            found = await columns(conn, "public")
            assert "org_privacy_changes" not in found and "small_mode_grace_days" not in found["organisations"]
            assert await conn.scalar(text("SELECT min_group FROM organisations WHERE org_id = :o"), {"o": org}) == 4  # the mode itself survives
        await asyncio.to_thread(command.upgrade, cfg, "head")
        async with engine.connect() as conn:
            found = await columns(conn, "public")
            assert "small_mode_grace_days" in found["organisations"] and "org_privacy_changes" in found
            assert await conn.scalar(text("SELECT count(*) FROM org_privacy_changes")) == 0  # a request is not a record that must survive
    finally:
        await asyncio.to_thread(command.upgrade, cfg, "head")
        async with engine.begin() as conn:
            await conn.execute(text("DELETE FROM org_privacy_changes"))
            await conn.execute(text("DELETE FROM organisations WHERE org_id = :o"), {"o": org})
            await conn.execute(text("DELETE FROM users WHERE user_id = :u"), {"u": user})


async def test_0058_trends_table_upgrades_and_downgrades(engine, migrated_url, monkeypatch):
    import asyncio

    from alembic import command
    from alembic.config import Config
    root = Path(__file__).resolve().parents[1]
    monkeypatch.setenv("DATABASE_URL", migrated_url)
    cfg = Config(str(root / "alembic.ini"))
    cfg.set_main_option("script_location", str(root / "migrations"))
    async with engine.connect() as conn:
        cols = {r[0] for r in (await conn.execute(text("SELECT column_name FROM information_schema.columns WHERE table_name = 'group_daily_trends'"))).all()}
    assert {"org_id", "group_id", "day", "spend", "calls"} <= cols
    try:
        await asyncio.to_thread(command.downgrade, cfg, "0057")
        async with engine.connect() as conn:
            assert await conn.scalar(text("SELECT to_regclass('public.group_daily_trends')")) is None
    finally:
        await asyncio.to_thread(command.upgrade, cfg, "head")
    async with engine.connect() as conn:
        assert await conn.scalar(text("SELECT to_regclass('public.group_daily_trends')")) is not None
