"""Slack and Microsoft Teams heads-ups for a company (Settings > Notifications).

An owner or admin pastes an incoming-webhook address. When a heads-up that is switched on, and not snoozed or muted, appears, one short
plain-words message goes to that channel. The message is the in-app heads-up's own title and sentence (group name, kind, aggregate
wording): nothing about a person, a prompt or an email, and only groups the privacy engine shows, because the heads-ups come from the
same list as the app (`portal_analytics._alerts`).

The address is stored encrypted (security.encrypt_alert_text), never returned (only 'connected' and its last 4 characters) and never
logged. Delivery is a scheduler job (`chat-alerts`, with a heartbeat) so a request never waits on Slack. Each heads-up is posted once:
a row keyed by kind, group and week is claimed before the post. A failed post is retried a few times with a growing wait, then left;
the failure shows in the settings card in plain words."""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime, timedelta

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ..alerts import chat_post
from ..config import Settings, get_settings
from ..db import get_session
from ..models import OrgChatChannel, OrgChatPost, OrgEvent, User
from ..schemas import Model
from ..security import decrypt_alert_text, encrypt_alert_text
from .access import current_user
from .portal_alert_controls import _admin, kind_label

log = logging.getLogger("agent_memory.chat_alerts")
router = APIRouter(tags=["heads-up controls"])
O = "/v1/organisations/{org_id}"

MAX_ATTEMPTS = 4          # a failed post is tried this many times in all
RETRY_AFTER = timedelta(minutes=10)  # times the attempt number
MAX_PER_RUN = 5           # at most this many posts for one company per run, so a burst never floods a channel
SERVICE_NAMES = {"slack": "Slack", "teams": "Microsoft Teams"}
TEST_TEXT = "TokenHeron test message: heads-ups for your company will be posted in this channel."


class ChatChannelOut(Model):
    connected: bool
    service: str | None = Field(default=None, description="'slack' or 'teams' once connected")
    service_name: str | None = None
    address_ending: str | None = Field(default=None, description="The last 4 characters of the saved address. The address itself is never shown")
    last_post_failed: str | None = Field(default=None, description="Plain words on why the last post failed; empty when the last post worked")
    failed_in_a_row: int = 0
    last_ok_at: datetime | None = None
    help: str


class ChatChannelPut(Model):
    url: str = Field(max_length=700, description="The incoming-webhook address from Slack or Teams. Kept secret: never shown again")


class ChatTestOut(Model):
    ok: bool
    message: str
    channel: ChatChannelOut


HELP = ("Paste an incoming-webhook address from Slack or Microsoft Teams. When a heads-up that is switched on appears, a short message "
        "with the group name and the plain sentence is posted there. It never contains a person, a prompt or an email.")


def _out(row: OrgChatChannel | None) -> ChatChannelOut:
    if row is None:
        return ChatChannelOut(connected=False, help=HELP)
    return ChatChannelOut(connected=True, service=row.service, service_name=SERVICE_NAMES[row.service], address_ending=row.url_last4,
                          last_post_failed=row.last_error, failed_in_a_row=row.fail_count, last_ok_at=row.last_ok_at, help=HELP)


def _reveal(row: OrgChatChannel, key: str) -> str:
    return decrypt_alert_text(row.url_encrypted, key)


# ------------------------------------------------------------------ routes (owner or admin)
@router.get(O + "/notifications/chat", response_model=ChatChannelOut, summary="Slack or Teams heads-ups: status", description="Needs: an owner or admin. Never returns the address.")
async def get_chat(org_id: uuid.UUID, user: User = Depends(current_user), session: AsyncSession = Depends(get_session)) -> ChatChannelOut:
    await _admin(session, user, org_id)
    return _out(await session.get(OrgChatChannel, org_id))


@router.put(O + "/notifications/chat", response_model=ChatChannelOut, summary="Connect Slack or Teams", description="Needs: an owner or admin. Only Slack and Teams incoming-webhook addresses are accepted.")
async def put_chat(org_id: uuid.UUID, body: ChatChannelPut, user: User = Depends(current_user), session: AsyncSession = Depends(get_session)) -> ChatChannelOut:
    await _admin(session, user, org_id)
    try:
        service = chat_post.check_address(body.url)
    except chat_post.BadAddress as exc:
        raise HTTPException(422, str(exc)) from None
    url = body.url.strip()
    row = await session.get(OrgChatChannel, org_id)
    token = encrypt_alert_text(url, get_settings().secret_key)
    if row is None:
        row = OrgChatChannel(org_id=org_id, service=service, url_encrypted=token, url_last4=url[-4:], fail_count=0, connected_by=user.user_id)
        session.add(row)
    else:
        row.service, row.url_encrypted, row.url_last4 = service, token, url[-4:]
        row.fail_count, row.last_error, row.connected_by, row.connected_at = 0, None, user.user_id, datetime.now(UTC)
    session.add(OrgEvent(org_id=org_id, actor_user_id=user.user_id, action="chat_alerts_connected", detail={"service": service}))
    await session.commit()
    return _out(row)


@router.post(O + "/notifications/chat/test", response_model=ChatTestOut, summary="Send a test message to Slack or Teams", description="Needs: an owner or admin.")
async def test_chat(org_id: uuid.UUID, user: User = Depends(current_user), session: AsyncSession = Depends(get_session)) -> ChatTestOut:
    await _admin(session, user, org_id)
    row = await session.get(OrgChatChannel, org_id)
    if row is None:
        raise HTTPException(409, "Connect Slack or Teams first.")
    try:
        await chat_post.post(_reveal(row, get_settings().secret_key), TEST_TEXT, transport=_TRANSPORT)
        row.last_error, row.fail_count, row.last_ok_at = None, 0, datetime.now(UTC)
        ok, msg = True, "Test message sent. Look in your channel."
    except chat_post.ChatPostFailed as exc:
        row.last_error, row.fail_count = str(exc), row.fail_count + 1
        ok, msg = False, str(exc)
    except Exception:  # an unreadable saved address (the server key changed)
        row.last_error, row.fail_count = "The saved address cannot be read. Paste it again.", row.fail_count + 1
        ok, msg = False, row.last_error
    await session.commit()
    return ChatTestOut(ok=ok, message=msg, channel=_out(row))


@router.delete(O + "/notifications/chat", response_model=ChatChannelOut, summary="Disconnect Slack or Teams", description="Needs: an owner or admin.")
async def delete_chat(org_id: uuid.UUID, user: User = Depends(current_user), session: AsyncSession = Depends(get_session)) -> ChatChannelOut:
    await _admin(session, user, org_id)
    row = await session.get(OrgChatChannel, org_id)
    if row is not None:
        await session.delete(row)
        session.add(OrgEvent(org_id=org_id, actor_user_id=user.user_id, action="chat_alerts_disconnected", detail={}))
        await session.commit()
    return _out(None)


# ------------------------------------------------------------------ delivery (scheduler job)
_TRANSPORT: httpx.AsyncBaseTransport | None = None  # tests set a fake; None means the real network


def message_for(alert) -> str:
    """The in-app title and sentence only, with the kind named in plain words."""
    return f"TokenHeron heads-up ({kind_label(alert.kind)}): {alert.title}. {alert.why}"


def key_for(alert, now: datetime) -> str:
    y, w, _ = now.isocalendar()
    return f"{alert.kind}:{alert.group_id or '-'}:{y}-W{w:02d}"


async def deliver_org(session: AsyncSession, org_id: uuid.UUID, *, secret_key: str, transport=None, now: datetime | None = None) -> int:
    """Post the company's new heads-ups once. Returns how many were sent."""
    from .portal_analytics import _alerts, _view  # lazy: portal_analytics imports the controls module

    now = now or datetime.now(UTC)
    row = await session.get(OrgChatChannel, org_id)
    if row is None:
        return 0
    done, _, _ = await _view(session, org_id, "30d", now=now)
    alerts = await _alerts(session, org_id, done, None, None)  # everything the app lists, minus snoozed, muted and switched-off
    have = {p.alert_key: p for p in (await session.execute(select(OrgChatPost).where(OrgChatPost.org_id == org_id))).scalars()}
    if row.baseline_at is None:
        # first pass after connecting: what is already open is not news, so it is not posted
        for a in alerts:
            await session.execute(insert(OrgChatPost).values(org_id=org_id, alert_key=key_for(a, now), status="skipped").on_conflict_do_nothing())
        row.baseline_at = now
        await session.commit()
        return 0
    try:
        url = _reveal(row, secret_key)
    except Exception:
        row.last_error = "The saved address cannot be read. Paste it again."
        await session.commit()
        return 0
    sent = 0
    for a in alerts:
        if sent >= MAX_PER_RUN:
            break
        key = key_for(a, now)
        prev = have.get(key)
        if prev is not None:
            if prev.status != "failed" or prev.attempts >= MAX_ATTEMPTS or (prev.last_attempt_at and now - prev.last_attempt_at < RETRY_AFTER * prev.attempts):
                continue
            claimed = (await session.execute(update(OrgChatPost).where(OrgChatPost.org_id == org_id, OrgChatPost.alert_key == key, OrgChatPost.status == "failed",
                                                                      OrgChatPost.attempts == prev.attempts)
                                             .values(status="pending", attempts=prev.attempts + 1, last_attempt_at=now))).rowcount
        else:
            claimed = (await session.execute(insert(OrgChatPost).values(org_id=org_id, alert_key=key, status="pending", attempts=1, last_attempt_at=now)
                                             .on_conflict_do_nothing())).rowcount
        await session.commit()  # the claim is saved before posting: two workers cannot both post it
        if not claimed:
            continue
        try:
            await chat_post.post(url, message_for(a), transport=transport)
        except chat_post.ChatPostFailed as exc:
            await session.execute(update(OrgChatPost).where(OrgChatPost.org_id == org_id, OrgChatPost.alert_key == key).values(status="failed"))
            row.fail_count, row.last_error = row.fail_count + 1, str(exc)
            await session.commit()
            log.warning("chat alert post failed for org %s", org_id)  # never the address
            break  # the channel itself is the problem: stop for this run
        await session.execute(update(OrgChatPost).where(OrgChatPost.org_id == org_id, OrgChatPost.alert_key == key).values(status="sent"))
        row.fail_count, row.last_error, row.last_ok_at = 0, None, now
        await session.commit()
        sent += 1
    return sent


async def run_chat_alerts(sessions: async_sessionmaker[AsyncSession], settings: Settings | None = None) -> int:
    """The scheduler's job: every company with a connected channel."""
    settings = settings or get_settings()
    async with sessions() as session:
        ids = (await session.execute(select(OrgChatChannel.org_id))).scalars().all()
    total = 0
    for org_id in ids:
        async with sessions() as session:
            total += await deliver_org(session, org_id, secret_key=settings.secret_key, transport=_TRANSPORT)
    return total
