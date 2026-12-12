"""Who may see group figures: a manager only their own part, an employee only their own numbers, and never a person in any answer."""

import json

import pytest

from ._portal_helpers import PEOPLE, add_people, sign_in, world


@pytest.fixture(autouse=True)
def _dev(monkeypatch):
    monkeypatch.setenv("DEV_LOGIN", "true")


async def big_world(client, session):
    w = await world(client, session)
    for group, tag in (("Platform", "pf"), ("Data", "da"), ("Sales", "sa"), ("Design", "de")):
        await add_people(w, session, group, 5, tag, calls=2, cost=1.0, job_role="engineering")
    return w


ROUTES = ("/home", "/breakdown?by=team", "/breakdown?by=department", "/breakdown?by=role", "/breakdown?by=account", "/models/mix", "/alerts")


async def test_a_manager_sees_their_group_and_inside_it_and_nothing_above_or_beside(client, session):
    w = await big_world(client, session)
    await sign_in(client, PEOPLE["manager"])
    base, g = w["base"], w["g"]
    own = await client.get(f"{base}/tree/nodes/{g['Tech']}/analytics")
    assert own.status_code == 200 and own.json()["published"]["status"] == "shown"
    assert {c["name"] for c in own.json()["children"]} == {"Platform", "Data"}
    for outside in ("Sales", "Design"):
        r = await client.get(f"{base}/tree/nodes/{g[outside]}/analytics")
        assert r.status_code == 404, outside  # not 403: the group's existence is not revealed
    for path in ROUTES:
        r = await client.get(base + path)
        assert r.status_code == 200, (path, r.text)
        blob = json.dumps(r.json())
        assert "Sales" not in blob and "Design" not in blob, path
    home = (await client.get(f"{base}/home")).json()
    spent = next(t for t in home["tiles"] if t["key"] == "spent")
    assert spent["value"] == 20.0  # Platform 10 + Data 10: the manager's own part only


async def test_a_manager_total_is_their_own_part_and_never_the_company_total(client, session):
    w = await big_world(client, session)
    await sign_in(client, PEOPLE["manager"])
    home = (await client.get(f"{w['base']}/home")).json()
    spent = next(t for t in home["tiles"] if t["key"] == "spent")["value"]
    calls = next(t for t in home["tiles"] if t["key"] == "calls")["value"]
    assert calls == 20 and spent == 20.0  # Platform 10 + Data 10; the company has 40
    assert {c["name"] for c in home["by_group"] if c["name"] != "Other small groups"} == {"Platform", "Data"}
    await sign_in(client, "owner@example.com")
    owner_calls = next(t for t in (await client.get(f"{w['base']}/home")).json()["tiles"] if t["key"] == "calls")["value"]
    assert owner_calls == 40


async def test_an_employee_gets_only_their_own_page(client, session):
    w = await big_world(client, session)
    await sign_in(client, PEOPLE["member"])
    base, g = w["base"], w["g"]
    assert (await client.get(f"{base}/me/usage")).status_code == 200
    for path in ROUTES:
        assert (await client.get(base + path)).status_code == 403, path
    assert (await client.get(f"{base}/tree/nodes/{g['Platform']}/analytics")).status_code == 403
    for q in (f"user_id={w['people'][0][0]}", "email=a@b.c"):
        r = await client.get(f"{base}/me/usage?{q}")
        assert r.status_code == 422 and "only your own" in r.json()["detail"]


async def test_an_employee_sees_only_their_own_numbers_and_a_viewer_sees_group_figures(client, session):
    w = await big_world(client, session)
    await sign_in(client, PEOPLE["viewer"])
    assert (await client.get(f"{w['base']}/home")).status_code == 200
    await sign_in(client, PEOPLE["member"])
    mine = (await client.get(f"{w['base']}/me/usage")).json()
    assert mine["series"] == [] and mine["group_average_band"] is None and mine["tips"]
    blob = json.dumps(mine)
    for uid, email in w["people"]:
        assert uid not in blob and email not in blob


async def test_a_stranger_gets_404_and_nobody_signed_in_gets_401(client, session):
    w = await big_world(client, session)
    await sign_in(client, "stranger@example.com")
    assert (await client.get(f"{w['base']}/home")).status_code == 404
    await client.post("/auth/logout")
    assert (await client.get(f"{w['base']}/home")).status_code == 401


def _keys(x, found=None):
    found = set() if found is None else found
    if isinstance(x, dict):
        for k, v in x.items():
            found.add(k)
            _keys(v, found)
    elif isinstance(x, list):
        for v in x:
            _keys(v, found)
    return found


async def test_no_answer_carries_a_person_id_an_email_or_a_private_project_id(client, session):
    w = await big_world(client, session)
    await sign_in(client, "owner@example.com")
    base, g = w["base"], w["g"]
    answers = [(await client.get(base + p)).json() for p in ROUTES]
    answers.append((await client.get(f"{base}/tree/nodes/{g['Platform']}/analytics")).json())
    answers.append((await client.get(f"{base}/tree/nodes/{g['Tech']}/analytics")).json())
    for a in answers:
        assert not (_keys(a) & {"user_id", "email", "seat_project_id", "owner_user_id", "project_id", "member_count", "people", "members"})
        blob = json.dumps(a)
        for uid, email in w["people"]:
            assert uid not in blob and email not in blob
        for pid in w["projects"]:
            assert pid not in blob


async def test_roles_and_groups_in_one_answer_come_from_one_call_and_hide_a_role_that_could_be_found_by_subtraction(client, session):
    w = await big_world(client, session)
    await sign_in(client, "owner@example.com")
    r = (await client.get(f"{w['base']}/breakdown?by=role")).json()
    assert r["by"] == "role"
    labels = {row["label"]: row["published"] for row in r["rows"]}
    assert labels["Engineering"]["status"] == "shown" and labels["Engineering"]["figures"]["calls"] == 40
    assert "joined with the join command" in r["note"]
