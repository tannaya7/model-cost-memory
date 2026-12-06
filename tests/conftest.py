"""Shared fixtures: a throwaway Postgres with the schema applied by Alembic.

Tests use TEST_DATABASE_URL when it is set (CI starts a Postgres service container and sets it).
Otherwise they start an embedded Postgres with pgvector (the `pgserver` package), so no Docker,
no Neon account and no network are needed. They never touch DATABASE_URL, so a development
database is never wiped by a test run.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

import httpx
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from agent_memory.api import app
from agent_memory.db import get_session

ROOT = Path(__file__).resolve().parents[1]

# The embedded Postgres library logs from an exit hook, after pytest has closed its capture stream, which
# prints a harmless "Logging error" at the very end of every run. Its own logs are not needed in test output.
logging.getLogger("pgserver").propagate = False
TABLES = ["email_outbox", "email_suppressions", "alerts", "call_groups", "outbox", "recommendations", "runs", "retests", "provider_keys", "model_catalog", "model_prices",
          "price_versions", "model_notices", "notice_sources", "official_prices", "price_sources",
          "jobs", "projects", "users", "flow_events", "recommendation_summaries", "task_summaries", "scheduler_heartbeats",
          "news_items", "org_notice_acks", "org_events", "org_invites", "memberships", "organisations"]


@pytest.fixture(scope="session")
def database_url(tmp_path_factory: pytest.TempPathFactory):
    external = os.environ.get("TEST_DATABASE_URL")
    if external:
        yield external
        return
    pgserver = pytest.importorskip("pgserver", reason="install pgserver or set TEST_DATABASE_URL")
    server = pgserver.get_server(tmp_path_factory.mktemp("pgdata"), cleanup_mode="stop")
    server.psql("CREATE DATABASE mcm_test;")
    base = server.get_uri()
    yield base.rsplit("/", 1)[0] + "/mcm_test"
    server.cleanup()


@pytest.fixture(scope="session")
def migrated_url(database_url: str) -> str:
    """The database after `alembic upgrade head`."""
    previous = os.environ.get("DATABASE_URL")
    os.environ["DATABASE_URL"] = database_url
    try:
        cfg = Config(str(ROOT / "alembic.ini"))
        cfg.set_main_option("script_location", str(ROOT / "migrations"))
        command.upgrade(cfg, "head")
    finally:
        if previous is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = previous
    return database_url


@pytest.fixture
async def engine(migrated_url: str):
    from agent_memory.config import normalize_database_url

    eng = create_async_engine(normalize_database_url(migrated_url))
    async with eng.begin() as conn:  # every test starts from empty tables
        await conn.execute(text("TRUNCATE " + ", ".join(TABLES) + " CASCADE"))
    yield eng
    await eng.dispose()


@pytest.fixture
async def session(engine) -> AsyncSession:
    async with async_sessionmaker(engine, expire_on_commit=False)() as s:
        yield s


@pytest.fixture
async def client(engine):
    sessions = async_sessionmaker(engine, expire_on_commit=False)

    async def override():
        async with sessions() as s:
            yield s

    app.dependency_overrides[get_session] = override
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        yield c
    app.dependency_overrides.clear()


# Test hosts (hooks.example, acme.example, ...) have no DNS. Outbound-URL checks resolve every name to a
# public documentation address instead, unless a test replaces the resolver to try a private one.
PUBLIC_TEST_ADDRESS = "93.184.215.14"


@pytest.fixture(autouse=True)
def fake_dns(monkeypatch):
    from agent_memory import urls

    async def resolve(host, port):
        return [PUBLIC_TEST_ADDRESS]

    monkeypatch.setattr(urls, "_resolve", resolve)


@pytest.fixture(autouse=True)
def no_summary_key(monkeypatch):
    """A key in the developer's shell must never make a real summary call from the tests."""
    monkeypatch.delenv("SUMMARY_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)


@pytest.fixture(autouse=True)
def fresh_limits():
    """Rate-limit buckets, daily run counts and stream slots start empty in every test."""
    from agent_memory import ratelimit

    ratelimit.reset()
    yield
    ratelimit.reset()
