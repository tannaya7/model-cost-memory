"""Slack and Teams heads-ups: the address allow-list, the secret, once-only delivery, muted and snoozed, what a message holds, who may use it.
No test touches the network: the transport is a fake."""

import json
import logging
import uuid
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import select

from agent_memory.alerts import chat_post
from agent_memory.auth import portal_chat_alerts as pca
from agent_memory.config import get_settings
from agent_memory.insights import portal_story
from agent_memory.models import OrgAlertMute, OrgChatChannel, OrgChatPost

from ._scope_world import EMAILS, scope_world
from ._teams_helpers import sign_in
from .test_alert_controls import with_budget_alert

SLACK = "https://hooks.slack.com/services/T0001/B0002/SECRETtokenAB3d"
TEAMS = "https://contoso.webhook.office.com/webhookb2/aaaa@bbbb/IncomingWebhook/cccc/dddd"
FLOW = "https://prod-12.westus.logic.azure.com/workflows/abc123/triggers/manual/paths/invoke?api-version=2016-06-01&sig=zzzzWXYZ"


@pytest.fixture(autouse=True)
def _dev(monkeypatch):
    monkeypatch.setenv("DEV_LOGIN", "true")
    portal_story.clear_cache()


class Fake:
    def __init__(self, status=200):
        self.status, self.sent = status, []

    @property
    def transport(self):
        def handler(req: httpx.Request):
            self.sent.append((str(req.url), json.loads(req.content)))
            return httpx.Response(self.status)
        return httpx.MockTransport(handler)


@pytest.mark.parametrize("url,service", [(SLACK, "slack"), (TEAMS, "teams"), (FLOW, "teams")])
def test_allowed_addresses(url, service):
    assert chat_post.check_address(url) == service


@pytest.mark.parametrize("url", [
    "", "http://hooks.slack.com/services/T/B/x", "https://hooks.slack.com/other/T/B/x", "https://hooks.slack.com/services/T/B",
    "https://evil.com/hooks.slack.com/services/T/B/x", "https://hooks.slack.com.evil.com/services/T/B/x",
    "https://127.0.0.1/services/T/B/x", "https://[::1]/webhookb2/x", "https://user:pw@hooks.slack.com/services/T/B/x",
    "https://hooks.slack.com:8443/services/T/B/x", "https://webhook.office.com/webhookb2/x", "https://a.b.webhook.office.com/webhookb2/x",
    "https://evilwebhook.office.com/webhookb2/x", "https://x.logic.azure.com/other/x", "https://x.logic.azure.com.evil.io/workflows/x",
    "https://169.254.169.254/workflows/x", "https://hooks.slack.com/services/../../x/y", "https://hooks.slack.com/services/T/B/x#frag",
    "https://hooks.slack.com/services/T/B/" + "x" * 700,
])
def test_rejected_addresses(url):
    with pytest.raises(chat_post.BadAddress):
        chat_post.check_address(url)


async def test_redirect_is_not_followed_and_is_a_failure():
    calls = []

    def handler(req):
        calls.append(str(req.url))
        return httpx.Response(302, headers={"location": "https://evil.example/x"})
    with pytest.raises(chat_post.ChatPostFailed):
        await chat_post.post(SLACK, "hi", transport=httpx.MockTransport(handler))
    assert calls == [SLACK]


async def test_post_failures_use_plain_words_without_the_address():
    for status in (404, 429, 500):
        with pytest.raises(chat_post.ChatPostFailed) as e:
            await chat_post.post(SLACK, "hi", transport=Fake(status).transport)
        assert "SECRETtoken" not in str(e.value) and "hooks.slack" not in str(e.value)


def test_message_text_is_plain():
    assert chat_post.clean("<!channel> <@U123> R&D `x` *b*") == "!channel U123 R and D x b"
    assert len(chat_post.clean("a" * 2000)) == chat_post.MAX_TEXT_CHARS


async def test_connect_never_returns_or_logs_the_address(client, session, monkeypatch, caplog):
    caplog.set_level(logging.DEBUG)
    w = await scope_world(client, session)
    base = w["base"]
    await sign_in(client, EMAILS["admin"])
    assert (await client.put(base + "/notifications/chat", json={"url": "https://evil.com/x"})).status_code == 422
    assert (await client.get(base + "/notifications/chat")).json()["connected"] is False
    r = await client.put(base + "/notifications/chat", json={"url": SLACK})
    assert r.status_code == 200 and r.json()["connected"] and r.json()["service"] == "slack" and r.json()["address_ending"] == "AB3d"
    fake = Fake()
    monkeypatch.setattr(pca, "_TRANSPORT", fake.transport)
    t = await client.post(base + "/notifications/chat/test")
    assert t.json()["ok"] is True and fake.sent[0][0] == SLACK
    bodies = [r.text, (await client.get(base + "/notifications/chat")).text, t.text, (await client.get(base + "/notifications")).text]
    for b in bodies:
        assert "SECRETtoken" not in b and "hooks.slack.com" not in b
    assert "SECRETtoken" not in caplog.text
    row = (await session.execute(select(OrgChatChannel))).scalars().one()
    assert "SECRETtoken" not in row.url_encrypted and row.url_encrypted != SLACK
    # a failing test shows plain words and counts
    monkeypatch.setattr(pca, "_TRANSPORT", Fake(404).transport)
    t = (await client.post(base + "/notifications/chat/test")).json()
    assert t["ok"] is False and t["channel"]["failed_in_a_row"] == 1 and "refused" in t["channel"]["last_post_failed"]
    assert "SECRETtoken" not in json.dumps(t)
    out = (await client.delete(base + "/notifications/chat")).json()
    assert out["connected"] is False and (await client.post(base + "/notifications/chat/test")).status_code == 409


async def _connected(client, session, people=True):
    w = await scope_world(client, session, people=people)
    await sign_in(client, EMAILS["admin"])
    assert (await client.put(w["base"] + "/notifications/chat", json={"url": TEAMS})).status_code == 200
    return w, uuid.UUID(w["org"])


async def _run(session, org, fake, now=None):
    portal_story.clear_cache()
    return await pca.deliver_org(session, org, secret_key=get_settings().secret_key, transport=fake.transport, now=now)


async def test_once_only_delivery_and_baseline(client, session):
    w, org = await _connected(client, session)
    from ._portal_helpers import add_people
    fake = Fake()
    await add_people(w, session, "Platform", 5, "pl")
    assert await _run(session, org, fake) == 0 and fake.sent == []   # first pass only notes what is already open
    await with_budget_alert(w, session)
    assert await _run(session, org, fake) == 1
    assert await _run(session, org, fake) == 0 and await _run(session, org, fake) == 0
    assert len(fake.sent) == 1
    url, body = fake.sent[0]
    assert url == TEAMS and "Spending limit warning" in body["text"] and "Platform" in body["text"]
    for bad in ("@", "<", "demo", "prompt"):
        assert bad not in body["text"].lower().replace("tokenheron", "")
    for e in EMAILS.values():
        assert e not in body["text"]
    ch = (await session.execute(select(OrgChatChannel))).scalars().one()
    assert ch.fail_count == 0 and ch.last_ok_at is not None


async def test_muted_and_snoozed_are_not_sent(client, session):
    w, org = await _connected(client, session)
    fake = Fake()
    await _run(session, org, fake)
    await with_budget_alert(w, session)
    await client.post(w["base"] + "/alerts/mute", json={"kind": "budget"})
    assert await _run(session, org, fake) == 0 and fake.sent == []
    await client.post(w["base"] + "/alerts/unmute", json={"kind": "budget"})
    await client.post(w["base"] + "/alerts/snooze", json={"kind": "budget", "group_id": w["g"]["Platform"], "days": 1})
    assert await _run(session, org, fake) == 0
    assert (await session.execute(select(OrgAlertMute))).scalars().first() is not None
    await client.put(w["base"] + "/notifications", json={"kinds": {"budget": False}})
    assert await _run(session, org, fake) == 0 and fake.sent == []


async def test_failure_is_counted_retried_with_limits(client, session):
    w, org = await _connected(client, session)
    fake = Fake(500)
    await _run(session, org, fake)
    await with_budget_alert(w, session)
    t0 = datetime.now(UTC)
    assert await _run(session, org, fake, t0) == 0 and len(fake.sent) == 1
    ch = (await session.execute(select(OrgChatChannel))).scalars().one()
    await session.refresh(ch)
    assert ch.fail_count == 1 and "error" in ch.last_error
    assert await _run(session, org, fake, t0 + timedelta(minutes=1)) == 0 and len(fake.sent) == 1  # waits before trying again
    for i in range(1, 10):
        await _run(session, org, fake, t0 + timedelta(hours=i))
    assert len(fake.sent) == pca.MAX_ATTEMPTS   # then it stops
    post = (await session.execute(select(OrgChatPost).where(OrgChatPost.status == "failed"))).scalars().one()
    assert post.attempts == pca.MAX_ATTEMPTS
    # a working channel posts it on a retry that is still allowed
    w2 = Fake()
    post.attempts = 1
    await session.commit()
    assert await _run(session, org, w2, t0 + timedelta(hours=20)) == 1


async def test_hidden_group_is_never_posted(client, session):
    w, org = await _connected(client, session, people=False)
    fake = Fake()
    await _run(session, org, fake)
    from agent_memory.models import Alert, Job, Project
    pid = "bud-" + uuid.uuid4().hex[:8]
    session.add(Project(project_id=pid, api_key_hash=uuid.uuid4().hex, organisation_id=org, name=pid, team_id=uuid.UUID(w["g"]["Platform"])))
    await session.flush()
    job = Job(project_id=pid, name="t", check_kind="ANSWER_KEY", check_config={"fields": ["t"]})
    session.add(job)
    await session.flush()
    session.add(Alert(job_id=job.job_id, kind="BUDGET", detail={}, dedupe_key="y"))
    await session.commit()   # no counting people in the group: the engine hides it
    assert await _run(session, org, fake) == 0 and fake.sent == []
