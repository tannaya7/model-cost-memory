"""Shared helpers for the sample-company tests (tests/test_demo_*.py): the five models in the model list, one loaded company per test run,
and a web client that does not wipe it."""

from __future__ import annotations

import asyncio
import time
from datetime import date

import httpx
import pytest
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from agent_memory.api import app
from agent_memory.config import normalize_database_url
from agent_memory.db import get_session
from agent_memory.models import CatalogEntry, Organisation
from agent_memory.simulation.demo_company import MODEL_PRICES, build_demo_company
from agent_memory.simulation.demo_loader import DEMO_ORG_ID, load_demo_company

TODAY = date(2026, 12, 2)
_state: dict = {}


async def add_models(session) -> None:
    """The five models and their list prices, as the real model list holds them (the tests' own throwaway database only)."""
    for name, (i, o) in MODEL_PRICES.items():
        if not (await session.execute(select(func.count()).select_from(CatalogEntry).where(CatalogEntry.model == name))).scalar_one():
            session.add(CatalogEntry(model=name, model_version=name, provider="anthropic", price_in_per_mtok=i, price_out_per_mtok=o,
                                     source="MANUAL"))
    await session.commit()


async def _ensure(url: str) -> dict:
    engine = create_async_engine(normalize_database_url(url))
    try:
        async with async_sessionmaker(engine, expire_on_commit=False)() as s:
            await add_models(s)
            if (await s.get(Organisation, DEMO_ORG_ID)) is not None and _state.get("seconds") is not None:
                return _state
            dc = build_demo_company(today=date.today())
            t = time.monotonic()
            report = await load_demo_company(s, dc)
            _state.update(dc=dc, seconds=time.monotonic() - t, report=report)
            return _state
    finally:
        await engine.dispose()


def loaded_company(url: str) -> dict:
    """Load Northwind into the throwaway database once, and again if another test module wiped the tables."""
    return asyncio.run(_ensure(url))


class SampleClient:
    """A web client on the real app, talking to the throwaway database, that never truncates anything."""

    def __init__(self, url: str):
        self.engine = create_async_engine(normalize_database_url(url))
        self.sessions = async_sessionmaker(self.engine, expire_on_commit=False)

    async def __aenter__(self) -> httpx.AsyncClient:
        async def override():
            async with self.sessions() as s:
                yield s

        app.dependency_overrides[get_session] = override
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
        return self.client

    async def __aexit__(self, *exc) -> None:
        await self.client.aclose()
        app.dependency_overrides.pop(get_session, None)
        await self.engine.dispose()


async def team_ids_by_name(session, org_id=DEMO_ORG_ID) -> dict[str, object]:
    rows = (await session.execute(text("SELECT name, team_id FROM teams WHERE org_id = :o AND deleted_at IS NULL"), {"o": org_id})).all()
    return {r[0]: r[1] for r in rows}


@pytest.fixture
def company(migrated_url):
    """The loaded company (sync, so it can start its own loop). Reloaded only if another test module wiped the tables."""
    info = loaded_company(migrated_url)
    info["url"] = migrated_url
    return info


@pytest.fixture
async def live(company):
    """A session on the throwaway database that leaves the loaded company alone."""
    engine = create_async_engine(normalize_database_url(company["url"]))
    async with async_sessionmaker(engine, expire_on_commit=False)() as s:
        yield s
    await engine.dispose()
