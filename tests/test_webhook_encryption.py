"""Webhook address and secret: stored encrypted, shown masked, decrypted only to send; the lock-up script; the 30-day default (0051)."""

import importlib.util
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
from sqlalchemy import text, update
from sqlalchemy.ext.asyncio import async_sessionmaker

from agent_memory import urls
from agent_memory.alerts.notifier import deliver_pending, retry_given_up_alerts
from agent_memory.alerts.webhook_store import get_secret, get_url, mask_secret, mask_url
from agent_memory.models import Alert, Job, Project
from agent_memory.projects import create_project
from agent_memory.security import generate_key, hash_key

URL = "https://hooks.example/services/T000/B000/SECRETTOKEN1234"
SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "encrypt_webhooks.py"


@pytest.fixture
def dev_login(monkeypatch):
    monkeypatch.setenv("DEV_LOGIN", "true")

    async def sign_in(client, email):
        await client.post("/auth/logout")
        assert (await client.post("/auth/dev/login", json={"email": email})).status_code == 200

    return sign_in


async def raw(session, pid):
    session.expire_all()
    return (await session.execute(text(
        "SELECT webhook_url, webhook_secret, webhook_url_encrypted, webhook_secret_encrypted FROM projects WHERE project_id = :p"), {"p": pid})).one()


async def with_alert(session, pid, **fields):
    session.add(Project(project_id=pid, api_key_hash=hash_key(generate_key()), **fields))
    await session.flush()
    job = Job(project_id=pid, name="invoice", check_kind="LATE_LABEL", check_config={})
    session.add(job)
    await session.flush()
    session.add(Alert(job_id=job.job_id, kind="SILENT_DROP", detail={"summary": "fell"}, dedupe_key="a"))
    await session.commit()
    return job


async def test_saving_an_address_stores_it_encrypted_and_the_api_shows_it_masked(client, dev_login, session):
    await dev_login(client, "ana@example.com")
    pid = (await client.post("/v1/projects", json={"name": "Hooks"})).json()["project"]["project_id"]
    saved = (await client.patch(f"/v1/projects/{pid}", json={"webhook_url": URL})).json()
    assert saved["webhook_url"] == "hooks.example/…1234" and "SECRETTOKEN" not in str(saved)
    first_secret = saved["webhook_secret_once"]
    assert first_secret.startswith("whsec_") and saved["webhook_secret"] == f"whsec_…{first_secret[-4:]}"
    row = await raw(session, pid)
    assert row.webhook_url is None and row.webhook_secret is None
    assert URL not in row.webhook_url_encrypted and first_secret not in row.webhook_secret_encrypted
    project = await session.get(Project, pid)
    assert get_url(project) == URL and get_secret(project) == first_secret
    # later reads show it masked, and never show the secret again
    again = (await client.get(f"/v1/projects/{pid}")).json()
    assert again["webhook_url"] == "hooks.example/…1234" and again["webhook_secret_once"] is None
    # a different address keeps the secret and shows nothing new once
    other = (await client.patch(f"/v1/projects/{pid}", json={"webhook_url": "https://hooks.example/other-9999"})).json()
    assert other["webhook_url"] == "hooks.example/…9999" and other["webhook_secret_once"] is None
    await session.refresh(project)
    assert get_secret(project) == first_secret
    # asking for a new secret shows it once
    rotated = (await client.patch(f"/v1/projects/{pid}", json={"new_webhook_secret": True})).json()
    assert rotated["webhook_secret_once"] and rotated["webhook_secret_once"] != first_secret
    # removing clears everything
    gone = (await client.patch(f"/v1/projects/{pid}", json={"webhook_url": None})).json()
    assert gone["webhook_url"] is None
    row = await raw(session, pid)
    assert row.webhook_url is None and row.webhook_url_encrypted is None


async def test_a_new_secret_needs_an_address_first(client, dev_login):
    await dev_login(client, "ana@example.com")
    pid = (await client.post("/v1/projects", json={"name": "Hooks"})).json()["project"]["project_id"]
    refused = await client.patch(f"/v1/projects/{pid}", json={"new_webhook_secret": True})
    assert refused.status_code == 422 and "add a webhook address first" in refused.json()["detail"]


async def test_an_old_plaintext_webhook_still_works_is_shown_masked_and_is_cleared_on_the_next_save(client, dev_login, session):
    await dev_login(client, "ana@example.com")
    pid = (await client.post("/v1/projects", json={"name": "Old"})).json()["project"]["project_id"]
    await session.execute(update(Project).where(Project.project_id == pid).values(webhook_url=URL, webhook_secret="whsec_legacysecret0001",
                                                                       webhook_url_encrypted=None, webhook_secret_encrypted=None))
    await session.commit()
    shown = (await client.get(f"/v1/projects/{pid}")).json()
    assert shown["webhook_url"] == "hooks.example/…1234" and shown["webhook_secret"] == "whsec_…0001" and "SECRETTOKEN" not in str(shown)
    await client.patch(f"/v1/projects/{pid}", json={"webhook_url": URL})
    row = await raw(session, pid)
    assert row.webhook_url is None and row.webhook_secret is None and row.webhook_url_encrypted and row.webhook_secret_encrypted
    project = await session.get(Project, pid)
    await session.refresh(project)
    assert get_secret(project) == "whsec_legacysecret0001"  # the secret receivers already use is kept


async def test_delivery_decrypts_to_send_and_signs_with_the_secret(session):
    from agent_memory.alerts.notifier import sign_v2
    from agent_memory.alerts.webhook_store import set_secret, set_url

    session.add(Project(project_id="enc", api_key_hash="h"))
    await session.flush()
    p = await session.get(Project, "enc")
    set_url(p, URL)
    set_secret(p, "whsec_realsecret")
    job = Job(project_id="enc", name="invoice", check_kind="LATE_LABEL", check_config={})
    session.add(job)
    await session.flush()
    session.add(Alert(job_id=job.job_id, kind="SILENT_DROP", detail={}, dedupe_key="a"))
    await session.commit()
    seen = []

    def ok(request: httpx.Request):
        seen.append(request)
        return httpx.Response(204)

    assert await deliver_pending(session, transport=httpx.MockTransport(ok)) == (1, 0)
    [req] = seen
    assert str(req.url) == URL
    stamp = req.headers["X-TokenHeron-Timestamp"]
    assert req.headers["X-TokenHeron-Signature-V2"] == sign_v2("whsec_realsecret", stamp, req.content)


async def test_delivery_still_rechecks_the_address_and_refuses_a_private_one(session, monkeypatch):
    from agent_memory.alerts.webhook_store import set_url

    await with_alert(session, "ssrf")
    p = await session.get(Project, "ssrf")
    set_url(p, "https://moved.example/hook")
    await session.commit()

    async def private(host, port):
        return ["10.0.0.5"]

    monkeypatch.setattr(urls, "_resolve", private)
    called = []
    assert await deliver_pending(session, transport=httpx.MockTransport(lambda r: called.append(r) or httpx.Response(204))) == (0, 1)
    assert called == []


async def test_giving_up_and_a_new_address_retries_with_encrypted_storage(session):
    from agent_memory.alerts.webhook_store import set_url

    await with_alert(session, "retry")
    p = await session.get(Project, "retry")
    set_url(p, URL)
    await session.commit()
    await session.execute(update(Alert).values(delivery_failed_at=datetime.now(UTC), delivery_attempts=10))
    await session.commit()
    assert await deliver_pending(session, transport=httpx.MockTransport(lambda r: httpx.Response(204))) == (0, 0)
    await retry_given_up_alerts(session, "retry")
    await session.commit()
    assert await deliver_pending(session, transport=httpx.MockTransport(lambda r: httpx.Response(204))) == (1, 0)


async def test_an_unreadable_saved_address_fails_that_delivery_with_a_plain_note_and_does_not_crash(session, monkeypatch):
    from agent_memory.alerts.webhook_store import set_url

    await with_alert(session, "badkey")
    p = await session.get(Project, "badkey")
    set_url(p, URL, "the-old-server-key-aaaaaaaaaaaaaaaaaaaaaaaa")
    await session.commit()
    monkeypatch.setenv("SECRET_KEY", "a-different-server-key-bbbbbbbbbbbbbbbbbbbbbbb")
    assert await deliver_pending(session, transport=httpx.MockTransport(lambda r: httpx.Response(204))) == (0, 1)
    session.expire_all()
    err = (await session.execute(text("SELECT last_error FROM alerts"))).scalar_one()
    assert "cannot be read" in err and "Settings" in err and "SECRETTOKEN" not in err


async def test_clearing_only_the_plaintext_columns_also_removes_the_encrypted_copy(session):
    """The departure path nulls webhook_url and webhook_secret; a database trigger clears the encrypted copy too."""
    from agent_memory.alerts.webhook_store import set_secret, set_url

    session.add(Project(project_id="dep", api_key_hash="h"))
    await session.flush()
    p = await session.get(Project, "dep")
    set_url(p, URL)
    set_secret(p, "whsec_x")
    await session.commit()
    assert (await raw(session, "dep")).webhook_url_encrypted
    await session.execute(update(Project).where(Project.project_id == "dep").values(webhook_url=None, webhook_secret=None))
    await session.commit()
    row = await raw(session, "dep")
    assert row.webhook_url_encrypted is None and row.webhook_secret_encrypted is None
    # an ordinary save of another field leaves the encrypted copy alone
    p = await session.get(Project, "dep")
    set_url(p, URL)
    await session.commit()
    await session.execute(update(Project).where(Project.project_id == "dep").values(name="Renamed"))
    await session.commit()
    assert (await raw(session, "dep")).webhook_url_encrypted


async def test_a_project_made_by_the_operator_script_keeps_its_webhook_encrypted(session):
    project, _key = await create_project(session, "op-made", webhook_url=URL)
    row = await raw(session, "op-made")
    assert row.webhook_url is None and row.webhook_secret is None and row.webhook_url_encrypted and row.webhook_secret_encrypted
    await session.refresh(project)
    assert get_url(project) == URL


def load_script():
    spec = importlib.util.spec_from_file_location("encrypt_webhooks_script", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


async def test_the_lock_up_script_looks_first_changes_only_with_apply_and_is_safe_to_repeat(engine, session, monkeypatch, capsys):
    monkeypatch.setenv("SECRET_KEY", "k" * 40)
    session.add_all([Project(project_id="old-a", api_key_hash="h", webhook_url=URL, webhook_secret="whsec_aaaa1111"),
                     Project(project_id="old-b", api_key_hash="h", webhook_url="https://hooks.example/b-5678"),
                     Project(project_id="none", api_key_hash="h")])
    await session.commit()
    script = load_script()
    sessions = async_sessionmaker(engine, expire_on_commit=False)

    async def nothing():
        return None

    monkeypatch.setattr(script, "session_factory", lambda: sessions)
    monkeypatch.setattr(script, "dispose_engine", nothing)

    assert await script.run(apply=False) == 0
    out = capsys.readouterr().out
    assert "would lock up" in out and "--apply" in out and "Nothing was changed" in out
    assert "SECRETTOKEN" not in out and "whsec_aaaa" not in out
    assert (await raw(session, "old-a")).webhook_url == URL  # nothing changed

    assert await script.run(apply=True) == 0
    out = capsys.readouterr().out
    assert "Locked up 2 project(s)" in out and "SECRETTOKEN" not in out and "whsec_aaaa" not in out and "hooks.example" not in out
    a = await raw(session, "old-a")
    assert a.webhook_url is None and a.webhook_secret is None and a.webhook_url_encrypted and a.webhook_secret_encrypted
    project = await session.get(Project, "old-a")
    assert get_url(project, "k" * 40) == URL and get_secret(project, "k" * 40) == "whsec_aaaa1111"

    first = (await raw(session, "old-a")).webhook_url_encrypted
    assert await script.run(apply=True) == 0
    assert "Locked up 0 project(s)" in capsys.readouterr().out
    assert (await raw(session, "old-a")).webhook_url_encrypted == first  # a second run changes nothing
    assert await script.run(apply=False) == 0
    assert "Nothing to do" in capsys.readouterr().out


async def test_the_lock_up_script_refuses_to_apply_without_a_secret_key_and_says_what_to_do(engine, monkeypatch, capsys):
    monkeypatch.delenv("SECRET_KEY", raising=False)
    script = load_script()
    assert await script.run(apply=True) == 2
    err = capsys.readouterr().err
    assert "SECRET_KEY is not set" in err and "run this again" in err


async def test_the_database_default_retention_is_30_days(session):
    await session.execute(text("INSERT INTO projects (project_id, slug, api_key_hash) VALUES ('ret30', 'ret30', 'h')"))
    await session.commit()
    assert (await session.execute(text("SELECT content_retention_days FROM projects WHERE project_id = 'ret30'"))).scalar_one() == 30


def test_masks_show_only_the_host_and_the_last_four_characters():
    assert mask_url(URL) == "hooks.example/…1234" and mask_url(None) is None
    assert mask_secret("whsec_abcdefgh") == "whsec_…efgh" and mask_secret("") is None


async def test_upgrade_and_downgrade_on_a_populated_database(engine, migrated_url, monkeypatch):
    import asyncio

    from alembic import command
    from alembic.config import Config

    root = Path(__file__).resolve().parents[1]
    monkeypatch.setenv("DATABASE_URL", migrated_url)
    monkeypatch.setenv("SECRET_KEY", "k" * 40)
    cfg = Config(str(root / "alembic.ini"))
    cfg.set_main_option("script_location", str(root / "migrations"))
    from agent_memory.security import encrypt_alert_text

    async with engine.begin() as conn:
        await conn.execute(text("INSERT INTO projects (project_id, slug, api_key_hash, webhook_url, webhook_secret) VALUES ('m1','m1','h','https://a.example/x','whsec_p')"))
        await conn.execute(text("INSERT INTO projects (project_id, slug, api_key_hash, webhook_url_encrypted, webhook_secret_encrypted) VALUES ('m2','m2','h',:u,:s)"),
                           {"u": encrypt_alert_text("https://b.example/y", "k" * 40), "s": encrypt_alert_text("whsec_q", "k" * 40)})
    try:
        await asyncio.to_thread(command.downgrade, cfg, "0050")
        async with engine.connect() as conn:
            cols = {r[0] for r in (await conn.execute(text("SELECT column_name FROM information_schema.columns WHERE table_name='projects'"))).all()}
            assert "webhook_url_encrypted" not in cols
            rows = dict((await conn.execute(text("SELECT project_id, webhook_url FROM projects WHERE project_id IN ('m1','m2')"))).all())
            assert rows == {"m1": "https://a.example/x", "m2": "https://b.example/y"}  # encrypted-only rows are restored as text
            assert (await conn.execute(text("SELECT column_default FROM information_schema.columns WHERE table_name='projects' AND column_name='content_retention_days'"))).scalar_one() == "90"
    finally:
        await asyncio.to_thread(command.upgrade, cfg, "head")
    async with engine.connect() as conn:
        assert (await conn.execute(text("SELECT webhook_url FROM projects WHERE project_id='m1'"))).scalar_one() == "https://a.example/x"  # nothing is encrypted by the migration itself
        assert (await conn.execute(text("SELECT column_default FROM information_schema.columns WHERE table_name='projects' AND column_name='content_retention_days'"))).scalar_one() == "30"
    async with engine.begin() as conn:
        await conn.execute(text("DELETE FROM projects WHERE project_id IN ('m1','m2')"))


async def test_the_downgrade_stops_with_a_clear_message_if_the_secret_key_is_wrong(engine, migrated_url, monkeypatch):
    import asyncio

    from alembic import command
    from alembic.config import Config

    root = Path(__file__).resolve().parents[1]
    monkeypatch.setenv("DATABASE_URL", migrated_url)
    monkeypatch.setenv("SECRET_KEY", "z" * 40)
    cfg = Config(str(root / "alembic.ini"))
    cfg.set_main_option("script_location", str(root / "migrations"))
    from agent_memory.security import encrypt_alert_text

    async with engine.begin() as conn:
        await conn.execute(text("INSERT INTO projects (project_id, slug, api_key_hash, webhook_url_encrypted) VALUES ('m3','m3','h',:u)"),
                           {"u": encrypt_alert_text("https://c.example/z", "k" * 40)})
    try:
        with pytest.raises(RuntimeError, match="Set SECRET_KEY to the same value the server uses"):
            await asyncio.to_thread(command.downgrade, cfg, "0050")
        async with engine.connect() as conn:  # nothing was changed: still at the newest version
            assert (await conn.execute(text("SELECT 1 FROM information_schema.columns WHERE table_name='projects' AND column_name='webhook_url_encrypted'"))).first()
    finally:
        async with engine.begin() as conn:
            await conn.execute(text("DELETE FROM projects WHERE project_id = 'm3'"))
