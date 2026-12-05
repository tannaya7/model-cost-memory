"""The sample company's start-up guard: config settings, and the data checks."""

import uuid

import pytest

from agent_memory.auth.portal_demo import demo_org_problem
from agent_memory.config import Settings, UnsafeSettings, check_startup, startup_problems
from agent_memory.models import Membership, Organisation, User

LONG = "s" * 40
ORG = str(uuid.uuid4())


def test_a_public_server_refuses_a_sample_company_that_is_not_confirmed_made_up():
    s = Settings(public_url="https://tokenheron.example", secret_key=LONG, demo_org_id=ORG)
    assert any("DEMO_ORG_IS_SYNTHETIC" in p for p in startup_problems(s))
    with pytest.raises(UnsafeSettings, match="DEMO_ORG_ID"):
        check_startup(s)


def test_a_public_server_starts_when_the_sample_company_is_confirmed():
    s = Settings(public_url="https://tokenheron.example", secret_key=LONG, demo_org_id=ORG, demo_org_is_synthetic=True)
    assert startup_problems(s) == []


def test_a_laptop_may_run_the_sample_without_the_confirmation_and_no_sample_is_fine():
    assert startup_problems(Settings(public_url="http://localhost:5174", demo_org_id=ORG)) == []
    assert startup_problems(Settings(public_url="https://tokenheron.example", secret_key=LONG)) == []


def test_an_id_that_is_not_an_id_is_refused_everywhere():
    problems = startup_problems(Settings(public_url="http://localhost:5174", demo_org_id="northwind"))
    assert any("DEMO_ORG_ID" in p and "id" in p for p in problems)


def test_the_flag_is_read_from_the_environment(monkeypatch):
    monkeypatch.setenv("DEMO_ORG_ID", ORG)
    monkeypatch.setenv("DEMO_ORG_IS_SYNTHETIC", "true")
    s = Settings.from_env()
    assert s.demo_org_id == ORG and s.demo_org_is_synthetic is True


async def _company(session, *, synthetic=True, email="ada@example.invalid", sub="demo:x:p1"):
    org = Organisation(name="Northwind Labs", is_synthetic=synthetic)
    user = User(google_sub=sub + str(uuid.uuid4()), email=email, name="Ada")
    session.add_all([org, user])
    await session.flush()
    session.add(Membership(org_id=org.org_id, user_id=user.user_id, role="member"))
    await session.flush()
    return org.org_id


async def test_a_company_not_marked_made_up_is_never_served(session):
    assert "not marked as made-up" in await demo_org_problem(session, await _company(session, synthetic=False))


async def test_a_member_with_a_real_looking_address_switches_the_sample_off(session):
    assert "example.invalid" in await demo_org_problem(session, await _company(session, email="ada@gmail.com"))


async def test_a_member_with_a_real_sign_in_id_switches_the_sample_off(session):
    assert "real sign-in id" in await demo_org_problem(session, await _company(session, sub="google-oauth2|"))


async def test_a_clean_made_up_company_passes_and_a_missing_one_does_not(session):
    assert await demo_org_problem(session, await _company(session)) is None
    assert "does not exist" in await demo_org_problem(session, uuid.uuid4())
